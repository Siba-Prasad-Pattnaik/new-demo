"""
Pytest configuration and fixtures for the automation module tests.
"""

import os
import pytest
from typing import Generator, Any, Dict, Optional
from unittest.mock import Mock, MagicMock, AsyncMock, patch

# SQLAlchemy & Alembic
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from alembic.config import Config
from alembic.command import upgrade, downgrade

# FastAPI
from fastapi.testclient import TestClient

# Our app & dependencies
from automation.main import app
from automation.dependencies import get_db, get_current_user
from automation.core.security import create_access_token, get_password_hash
from automation.core.config import Settings, settings
from automation.db.session import SessionLocal
from automation.db.base import Base
from automation.models.user import User, Role

# Mock clients
from automation.integrations.clients.claims_client import ClaimsClient
from automation.integrations.clients.crm_client import CRMClient
from automation.integrations.clients.email_client import EmailClient
from automation.integrations.clients.storage_client import StorageClient
from automation.integrations.clients.external_data_client import ExternalDataClient
from automation.integrations.ai.langchain_client import LangChainClient
from automation.core.cache import cache
from tasks.celery_app import celery_app

# -----------------------------------------------------------------------------
# Database Fixtures
# -----------------------------------------------------------------------------

@pytest.fixture(scope="session")
def alembic_config() -> Config:
    """Return Alembic configuration."""
    config = Config("alembic.ini")
    # Modify config to use in-memory SQLite for tests
    config.set_main_option("sqlalchemy.url", "sqlite:///:memory:")
    return config


@pytest.fixture(scope="session")
def alembic_engine(alembic_config: Config):
    """Create SQLite in-memory engine for Alembic migrations."""
    engine = create_engine("sqlite:///:memory:")
    return engine


@pytest.fixture(scope="session")
def apply_migrations(alembic_engine, alembic_config: Config):
    """Apply Alembic migrations up to head (including 0004_automation_schema_alignment)."""
    # Create all tables from base metadata first
    Base.metadata.create_all(bind=alembic_engine)
    
    # Then apply Alembic migrations
    with alembic_engine.begin() as connection:
        alembic_config.attributes['connection'] = connection
        upgrade(alembic_config, "head")
    
    yield alembic_engine
    
    # Cleanup - drop all tables
    Base.metadata.drop_all(bind=alembic_engine)


@pytest.fixture
def engine(apply_migrations):
    """Database engine fixture."""
    return apply_migrations


@pytest.fixture
def db_session(engine) -> Generator[Session, None, None]:
    """Create a fresh database session for each test."""
    connection = engine.connect()
    transaction = connection.begin()
    session = SessionLocal(bind=connection)
    
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def db(db_session):
    """Alias for db_session."""
    return db_session


# -----------------------------------------------------------------------------
# Authentication & Role Fixtures
# -----------------------------------------------------------------------------

ROLES = [
    "admin",
    "domain_expert", 
    "claims_processor",
    "underwriter",
    "operations_manager"
]


def create_role_token(role: str, user_id: int = 1) -> str:
    """Create a JWT token for a specific role."""
    token_data = {
        "sub": f"test_user_{role}",
        "user_id": user_id,
        "role": role,
        "email": f"{role}@example.com"
    }
    return create_access_token(token_data)


@pytest.fixture
def admin_token() -> str:
    """Admin role JWT token."""
    return create_role_token("admin")


@pytest.fixture
def domain_expert_token() -> str:
    """Domain expert role JWT token."""
    return create_role_token("domain_expert")


@pytest.fixture
def claims_processor_token() -> str:
    """Claims processor role JWT token."""
    return create_role_token("claims_processor")


@pytest.fixture
def underwriter_token() -> str:
    """Underwriter role JWT token."""
    return create_role_token("underwriter")


@pytest.fixture
def operations_manager_token() -> str:
    """Operations manager role JWT token."""
    return create_role_token("operations_manager")


@pytest.fixture(params=ROLES)
def role_token(request) -> str:
    """Parameterized fixture for all roles."""
    return create_role_token(request.param)


@pytest.fixture
def create_auth_token():
    """Factory to create auth tokens for different roles."""
    def _create_token(role: str, user_id: int = 1) -> str:
        return create_role_token(role, user_id)
    return _create_token


# -----------------------------------------------------------------------------
# Mock Client Fixtures
# -----------------------------------------------------------------------------

@pytest.fixture
def mock_langchain_client() -> Mock:
    """Mock LangChain client."""
    mock = Mock(spec=LangChainClient)
    mock.extract_from_document = MagicMock(return_value={
        "extracted_fields": {},
        "confidence_scores": {},
        "document_type": "test_document"
    })
    mock.classify_document = MagicMock(return_value="test_classification")
    mock.validate_arithmetic = MagicMock(return_value={"is_valid": True, "errors": []})
    return mock


@pytest.fixture
def mock_crm_client() -> Mock:
    """Mock CRM client."""
    mock = Mock(spec=CRMClient)
    mock.get_customer_info = MagicMock(return_value={
        "customer_id": "cust_123",
        "name": "Test Customer",
        "email": "customer@example.com",
        "status": "active"
    })
    mock.update_customer = MagicMock(return_value={"success": True})
    mock.create_contact = MagicMock(return_value={"contact_id": "contact_123"})
    return mock


@pytest.fixture
def mock_claims_client() -> Mock:
    """Mock claims client."""
    mock = Mock(spec=ClaimsClient)
    mock.get_claim_details = MagicMock(return_value={
        "claim_id": "claim_123",
        "status": "pending",
        "amount": 1000.00,
        "injured_worker": "John Doe"
    })
    mock.update_claim_status = MagicMock(return_value={"success": True})
    mock.create_claim_note = MagicMock(return_value={"note_id": "note_123"})
    mock.check_duplicate_claim = MagicMock(return_value={"is_duplicate": False, "similar_claims": []})
    return mock


@pytest.fixture
def mock_email_client() -> Mock:
    """Mock email client."""
    mock = Mock(spec=EmailClient)
    mock.send_email = MagicMock(return_value={"message_id": "msg_123", "status": "sent"})
    mock.send_template_email = MagicMock(return_value={"message_id": "msg_456", "status": "sent"})
    mock.get_email_status = MagicMock(return_value={"status": "delivered"})
    return mock


@pytest.fixture
def mock_storage_client() -> Mock:
    """Mock storage client."""
    mock = Mock(spec=StorageClient)
    mock.upload_file = MagicMock(return_value={"file_url": "https://storage.example.com/file123", "file_id": "file_123"})
    mock.download_file = MagicMock(return_value=b"test file content")
    mock.delete_file = MagicMock(return_value={"success": True})
    mock.get_file_metadata = MagicMock(return_value={"size": 1024, "content_type": "application/pdf"})
    return mock


@pytest.fixture
def mock_external_data_client() -> Mock:
    """Mock external data client."""
    mock = Mock(spec=ExternalDataClient)
    mock.fetch_risk_data = MagicMock(return_value={"risk_score": 0.3, "factors": ["low"]})
    mock.fetch_regulatory_data = MagicMock(return_value={"compliance": True, "requirements": []})
    mock.fetch_market_data = MagicMock(return_value={"trends": [], "indicators": {}})
    return mock


# -----------------------------------------------------------------------------
# Test Client Fixtures with Authentication
# -----------------------------------------------------------------------------

@pytest.fixture
def test_client(db_session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient fixture with database dependency override."""
    
    def override_get_db():
        try:
            yield db_session
        finally:
            pass
    
    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


@pytest.fixture
def admin_client(test_client, admin_token) -> TestClient:
    """Authenticated TestClient with admin role."""
    test_client.headers.update({"Authorization": f"Bearer {admin_token}"})
    return test_client


@pytest.fixture
def domain_expert_client(test_client, domain_expert_token) -> TestClient:
    """Authenticated TestClient with domain expert role."""
    test_client.headers.update({"Authorization": f"Bearer {domain_expert_token}"})
    return test_client


@pytest.fixture
def claims_processor_client(test_client, claims_processor_token) -> TestClient:
    """Authenticated TestClient with claims processor role."""
    test_client.headers.update({"Authorization": f"Bearer {claims_processor_token}"})
    return test_client


@pytest.fixture
def underwriter_client(test_client, underwriter_token) -> TestClient:
    """Authenticated TestClient with underwriter role."""
    test_client.headers.update({"Authorization": f"Bearer {underwriter_token}"})
    return test_client


@pytest.fixture
def operations_manager_client(test_client, operations_manager_token) -> TestClient:
    """Authenticated TestClient with operations manager role."""
    test_client.headers.update({"Authorization": f"Bearer {operations_manager_token}"})
    return test_client


@pytest.fixture(params=ROLES)
def role_client(request, test_client, create_auth_token) -> TestClient:
    """Parameterized TestClient fixture for all roles."""
    token = create_auth_token(request.param)
    test_client.headers.update({"Authorization": f"Bearer {token}"})
    return test_client


# -----------------------------------------------------------------------------
# Cache & Celery Fixtures
# -----------------------------------------------------------------------------

@pytest.fixture
def in_memory_cache():
    """Force in-memory cache for tests."""
    # Clear cache before test
    cache.clear()
    
    # Configure cache to use memory backend
    original_backend = cache.backend
    cache.configure(backend="memory")
    
    yield cache
    
    # Restore original backend
    cache.configure(backend=original_backend)
    cache.clear()


@pytest.fixture
def celery_eager_mode():
    """Configure Celery to run tasks eagerly (synchronously) in tests."""
    original_task_always_eager = celery_app.conf.task_always_eager
    original_task_eager_propagates = celery_app.conf.task_eager_propagates
    
    celery_app.conf.update(
        task_always_eager=True,
        task_eager_propagates=True,
        broker_url="memory://",
        result_backend="cache+memory://"
    )
    
    yield
    
    # Restore original settings
    celery_app.conf.update(
        task_always_eager=original_task_always_eager,
        task_eager_propagates=original_task_eager_propagates
    )


# -----------------------------------------------------------------------------
# User Fixtures
# -----------------------------------------------------------------------------

@pytest.fixture
def test_admin_user(db_session) -> User:
    """Create a test admin user."""
    user = User(
        email="admin@example.com",
        hashed_password=get_password_hash("testpassword"),
        full_name="Test Admin",
        role=Role.ADMIN,
        is_active=True
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def test_domain_expert_user(db_session) -> User:
    """Create a test domain expert user."""
    user = User(
        email="expert@example.com",
        hashed_password=get_password_hash("testpassword"),
        full_name="Test Domain Expert",
        role=Role.DOMAIN_EXPERT,
        is_active=True
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def test_claims_processor_user(db_session) -> User:
    """Create a test claims processor user."""
    user = User(
        email="processor@example.com",
        hashed_password=get_password_hash("testpassword"),
        full_name="Test Claims Processor",
        role=Role.CLAIMS_PROCESSOR,
        is_active=True
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def test_underwriter_user(db_session) -> User:
    """Create a test underwriter user."""
    user = User(
        email="underwriter@example.com",
        hashed_password=get_password_hash("testpassword"),
        full_name="Test Underwriter",
        role=Role.UNDERWRITER,
        is_active=True
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def test_operations_manager_user(db_session) -> User:
    """Create a test operations manager user."""
    user = User(
        email="manager@example.com",
        hashed_password=get_password_hash("testpassword"),
        full_name="Test Operations Manager",
        role=Role.OPERATIONS_MANAGER,
        is_active=True
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


# -----------------------------------------------------------------------------
# Mock Dependency Injection Fixtures
# -----------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def mock_external_clients(
    mock_langchain_client,
    mock_crm_client,
    mock_claims_client,
    mock_email_client,
    mock_storage_client,
    mock_external_data_client
):
    """
    Auto-use fixture to mock all external clients.
    
    This ensures no test makes actual network calls to external services.
    """
    with patch("automation.integrations.ai.langchain_client.LangChainClient", return_value=mock_langchain_client), \
         patch("automation.integrations.clients.crm_client.CRMClient", return_value=mock_crm_client), \
         patch("automation.integrations.clients.claims_client.ClaimsClient", return_value=mock_claims_client), \
         patch("automation.integrations.clients.email_client.EmailClient", return_value=mock_email_client), \
         patch("automation.integrations.clients.storage_client.StorageClient", return_value=mock_storage_client), \
         patch("automation.integrations.clients.external_data_client.ExternalDataClient", return_value=mock_external_data_client):
        yield