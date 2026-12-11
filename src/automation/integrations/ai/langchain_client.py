"""
LangChain service abstraction for AI interactions with configurable providers,
caching, retry logic, and audit logging.
"""

import json
import time
import hashlib
import logging
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, TypeVar, Generic, Union
from enum import Enum
from datetime import datetime

from pydantic import BaseModel, Field, ValidationError
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from src.automation.core.config import settings

logger = logging.getLogger(__name__)

T = TypeVar('T', bound=BaseModel)


class AIModelProvider(str, Enum):
    """Supported AI model providers."""
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    MOCK = "mock"


class PromptVersion(BaseModel):
    """Versioned prompt metadata."""
    version: str = Field(..., description="Semantic version of the prompt")
    description: str = Field(..., description="Description of prompt changes")
    created_at: datetime = Field(default_factory=datetime.now)


class AICallLog(BaseModel):
    """Audit log for AI interactions."""
    prompt_version: str
    model: str
    provider: AIModelProvider
    latency_ms: int
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    cached: bool = False
    timestamp: datetime = Field(default_factory=datetime.now)
    # Note: No PII stored here


class AIResponse(BaseModel):
    """Generic AI response wrapper."""
    content: str
    metadata: Dict[str, Any] = Field(default_factory=dict)
    model: str
    provider: AIModelProvider


class AIServiceInterface(ABC):
    """Abstract interface for AI services."""
    
    @abstractmethod
    async def generate(
        self,
        prompt: str,
        prompt_version: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> AIResponse:
        """Generate a response from the AI model."""
        pass
    
    @abstractmethod
    async def generate_structured(
        self,
        prompt: str,
        prompt_version: str,
        response_model: type[T],
        system_prompt: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> T:
        """Generate a structured response validated by Pydantic model."""
        pass
    
    @abstractmethod
    def get_cache_key(
        self,
        prompt: str,
        prompt_version: str,
        model: str,
        temperature: float,
        max_tokens: Optional[int] = None
    ) -> str:
        """Generate deterministic cache key."""
        pass


class BaseAIService(AIServiceInterface):
    """Base implementation with caching, retry, and logging."""
    
    def __init__(
        self,
        provider: AIModelProvider,
        model: str,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        cache_ttl: int = 3600,  # 1 hour default
        max_retries: int = 3,
        retry_multiplier: float = 1.5,
        retry_jitter: bool = True
    ):
        self.provider = provider
        self.model = model
        self.api_key = api_key
        self.base_url = base_url
        self.cache_ttl = cache_ttl
        self.max_retries = max_retries
        self.retry_multiplier = retry_multiplier
        self.retry_jitter = retry_jitter
        
        # Initialize cache
        self._cache: Dict[str, tuple[str, float]] = {}  # in-memory fallback
        self._redis_client = None
        self._init_cache()
        
        # Initialize provider-specific client
        self._client = self._init_client()
    
    def _init_cache(self) -> None:
        """Initialize Redis cache connection if available."""
        if settings.REDIS_URL:
            try:
                self._redis_client = Redis.from_url(
                    settings.REDIS_URL,
                    decode_responses=True,
                    socket_connect_timeout=2,
                    socket_timeout=2
                )
                # Test connection
                self._redis_client.ping()
                logger.info(f"Connected to Redis cache at {settings.REDIS_URL}")
            except (RedisConnectionError, Exception) as e:
                logger.warning(f"Redis connection failed, using in-memory cache: {e}")
                self._redis_client = None
        else:
            logger.info("No REDIS_URL configured, using in-memory cache")
    
    @abstractmethod
    def _init_client(self) -> Any:
        """Initialize provider-specific client."""
        pass
    
    def get_cache_key(
        self,
        prompt: str,
        prompt_version: str,
        model: str,
        temperature: float,
        max_tokens: Optional[int] = None
    ) -> str:
        """Generate deterministic cache key."""
        key_str = f"{self.provider}:{model}:{prompt_version}:{prompt}:{temperature}"
        if max_tokens:
            key_str += f":{max_tokens}"
        
        # Use SHA256 for consistent length
        return hashlib.sha256(key_str.encode()).hexdigest()
    
    def _get_cached(self, cache_key: str) -> Optional[str]:
        """Get cached response if available."""
        if self._redis_client:
            try:
                cached = self._redis_client.get(cache_key)
                if cached:
                    return cached
            except Exception as e:
                logger.warning(f"Redis cache get failed: {e}")
        
        # Fallback to in-memory cache
        if cache_key in self._cache:
            content, timestamp = self._cache[cache_key]
            if time.time() - timestamp < self.cache_ttl:
                return content
        
        return None
    
    def _set_cached(self, cache_key: str, content: str) -> None:
        """Cache response."""
        timestamp = time.time()
        
        if self._redis_client:
            try:
                self._redis_client.setex(cache_key, self.cache_ttl, content)
            except Exception as e:
                logger.warning(f"Redis cache set failed: {e}")
                # Fallback to in-memory
                self._cache[cache_key] = (content, timestamp)
        else:
            self._cache[cache_key] = (content, timestamp)
    
    def _log_interaction(
        self,
        prompt_version: str,
        latency_ms: int,
        cached: bool,
        prompt_tokens: Optional[int] = None,
        completion_tokens: Optional[int] = None,
        total_tokens: Optional[int] = None
    ) -> None:
        """Log AI interaction for audit."""
        log_entry = AICallLog(
            prompt_version=prompt_version,
            model=self.model,
            provider=self.provider,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            cached=cached
        )
        
        logger.info(
            f"AI call: {self.provider.value}/{self.model} "
            f"(v{prompt_version}), latency: {latency_ms}ms, "
            f"cached: {cached}, tokens: {total_tokens}"
        )
        
        # Here you could send to a dedicated audit log service
        # For now, we just log at INFO level
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1.5, min=1, max=10),
        retry=retry_if_exception_type(Exception),
        reraise=True
    )
    async def generate(
        self,
        prompt: str,
        prompt_version: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> AIResponse:
        """Generate a response with caching, retry, and logging."""
        start_time = time.time()
        
        # Check cache
        cache_key = self.get_cache_key(
            prompt=prompt,
            prompt_version=prompt_version,
            model=self.model,
            temperature=temperature,
            max_tokens=max_tokens
        )
        
        cached_content = self._get_cached(cache_key)
        if cached_content:
            latency_ms = int((time.time() - start_time) * 1000)
            self._log_interaction(
                prompt_version=prompt_version,
                latency_ms=latency_ms,
                cached=True
            )
            return AIResponse(
                content=cached_content,
                model=self.model,
                provider=self.provider,
                metadata={"cached": True}
            )
        
        # Generate fresh response
        try:
            if self.provider == AIModelProvider.MOCK or not self.api_key:
                content = self._generate_mock(prompt)
                token_info = None
            else:
                content, token_info = await self._call_provider(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    **kwargs
                )
            
            latency_ms = int((time.time() - start_time) * 1000)
            
            # Cache the response
            self._set_cached(cache_key, content)
            
            # Log the interaction
            self._log_interaction(
                prompt_version=prompt_version,
                latency_ms=latency_ms,
                cached=False,
                prompt_tokens=token_info.get("prompt_tokens") if token_info else None,
                completion_tokens=token_info.get("completion_tokens") if token_info else None,
                total_tokens=token_info.get("total_tokens") if token_info else None
            )
            
            return AIResponse(
                content=content,
                model=self.model,
                provider=self.provider,
                metadata={"cached": False}
            )
            
        except Exception as e:
            latency_ms = int((time.time() - start_time) * 1000)
            logger.error(f"AI generation failed after {latency_ms}ms: {e}")
            raise
    
    @abstractmethod
    async def _call_provider(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> tuple[str, Optional[Dict[str, int]]]:
        """Call the actual provider API."""
        pass
    
    def _generate_mock(self, prompt: str) -> str:
        """Generate deterministic mock response for preview mode."""
        # Deterministic hash-based mock response
        prompt_hash = hashlib.sha256(prompt.encode()).hexdigest()[:16]
        
        mock_responses = [
            f"This is a mock AI response for demonstration. Prompt hash: {prompt_hash}",
            f"Mock analysis complete. Based on your query, I would suggest reviewing the template. Hash: {prompt_hash}",
            f"Preview mode active. The actual AI service would process: '{prompt[:50]}...'"
        ]
        
        # Deterministic selection based on hash
        selection_idx = int(prompt_hash, 16) % len(mock_responses)
        return mock_responses[selection_idx]
    
    async def generate_structured(
        self,
        prompt: str,
        prompt_version: str,
        response_model: type[T],
        system_prompt: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> T:
        """Generate structured response with validation."""
        try:
            # Get raw response
            response = await self.generate(
                prompt=prompt,
                prompt_version=prompt_version,
                system_prompt=system_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                **kwargs
            )
            
            # Parse and validate
            try:
                parsed = json.loads(response.content)
            except json.JSONDecodeError:
                # Try to extract JSON if wrapped in text
                import re
                json_match = re.search(r'\{.*\}', response.content, re.DOTALL)
                if json_match:
                    parsed = json.loads(json_match.group())
                else:
                    raise ValidationError(
                        f"Response is not valid JSON: {response.content[:200]}..."
                    )
            
            # Validate with Pydantic
            validated = response_model(**parsed)
            return validated
            
        except ValidationError as e:
            logger.error(f"Model output validation failed: {e}")
            raise
        except Exception as e:
            logger.error(f"Structured generation failed: {e}")
            raise


class OpenAIService(BaseAIService):
    """OpenAI implementation."""
    
    def __init__(self, **kwargs):
        super().__init__(provider=AIModelProvider.OPENAI, **kwargs)
    
    def _init_client(self) -> Any:
        """Initialize OpenAI client."""
        if self.provider == AIModelProvider.MOCK or not self.api_key:
            return None
        
        try:
            from openai import AsyncOpenAI
            return AsyncOpenAI(
                api_key=self.api_key,
                base_url=self.base_url
            )
        except ImportError:
            logger.warning("OpenAI package not installed")
            return None
    
    async def _call_provider(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> tuple[str, Optional[Dict[str, int]]]:
        """Call OpenAI API."""
        if not self._client:
            raise ValueError("OpenAI client not initialized")
        
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        
        response = await self._client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs
        )
        
        content = response.choices[0].message.content or ""
        token_info = {
            "prompt_tokens": response.usage.prompt_tokens,
            "completion_tokens": response.usage.completion_tokens,
            "total_tokens": response.usage.total_tokens
        }
        
        return content, token_info


class AnthropicService(BaseAIService):
    """Anthropic implementation."""
    
    def __init__(self, **kwargs):
        super().__init__(provider=AIModelProvider.ANTHROPIC, **kwargs)
    
    def _init_client(self) -> Any:
        """Initialize Anthropic client."""
        if self.provider == AIModelProvider.MOCK or not self.api_key:
            return None
        
        try:
            from anthropic import AsyncAnthropic
            return AsyncAnthropic(
                api_key=self.api_key,
                base_url=self.base_url
            )
        except ImportError:
            logger.warning("Anthropic package not installed")
            return None
    
    async def _call_provider(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> tuple[str, Optional[Dict[str, int]]]:
        """Call Anthropic API."""
        if not self._client:
            raise ValueError("Anthropic client not initialized")
        
        response = await self._client.messages.create(
            model=self.model,
            system=system_prompt or "",
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
            max_tokens=max_tokens or 4096,
            **kwargs
        )
        
        content = response.content[0].text
        token_info = {
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens
        }
        
        return content, token_info


class MockAIService(BaseAIService):
    """Mock service for preview mode."""
    
    def __init__(self):
        super().__init__(
            provider=AIModelProvider.MOCK,
            model="mock-model",
            api_key=None
        )
    
    def _init_client(self) -> Any:
        return None
    
    async def _call_provider(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> tuple[str, Optional[Dict[str, int]]]:
        """Return mock response."""
        return self._generate_mock(prompt), None


def create_ai_service() -> BaseAIService:
    """Factory function to create AI service based on configuration."""
    from src.automation.core.config import settings
    
    provider_config = settings.AI_PROVIDER.lower()
    api_key = settings.AI_API_KEY
    
    if not api_key or api_key == "mock":
        logger.info("No API key configured or mock mode enabled, using MockAIService")
        return MockAIService()
    
    if provider_config == AIModelProvider.OPENAI.value:
        return OpenAIService(
            model=settings.AI_MODEL or "gpt-4-turbo-preview",
            api_key=api_key,
            base_url=settings.AI_BASE_URL,
            cache_ttl=settings.AI_CACHE_TTL or 3600,
            max_retries=settings.AI_MAX_RETRIES or 3
        )
    elif provider_config == AIModelProvider.ANTHROPIC.value:
        return AnthropicService(
            model=settings.AI_MODEL or "claude-3-opus-20240229",
            api_key=api_key,
            base_url=settings.AI_BASE_URL,
            cache_ttl=settings.AI_CACHE_TTL or 3600,
            max_retries=settings.AI_MAX_RETRIES or 3
        )
    else:
        logger.warning(f"Unknown provider {provider_config}, falling back to mock")
        return MockAIService()


# Singleton instance
_ai_service_instance: Optional[BaseAIService] = None


def get_ai_service() -> BaseAIService:
    """Get singleton AI service instance."""
    global _ai_service_instance
    if _ai_service_instance is None:
        _ai_service_instance = create_ai_service()
    return _ai_service_instance