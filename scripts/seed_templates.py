#!/usr/bin/env python3
"""
Seed process templates for automation module.
This script creates initial process templates for development and testing.
"""
import sys
import os
import logging
from datetime import datetime, timedelta
import json

# Add the parent directory to the path to import from src/
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from src.automation.db.database import SessionLocal, engine
from src.automation.models.process import Process
from src.automation.models.process_version import ProcessVersion
from src.automation.models.process_template import ProcessTemplate

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def seed_templates(db: Session):
    """Seed initial process templates."""
    templates_data = [
        {
            "name": "Worker's Compensation Claim Processing",
            "description": "Standard workflow for processing worker's compensation claims",
            "config_json": {
                "stages": [
                    {
                        "name": "Plan",
                        "description": "Initial planning and requirements gathering",
                        "required": True,
                        "order": 1,
                        "ai_prompts": [
                            {
                                "name": "document_analysis",
                                "description": "Analyze incident reports and medical documents",
                                "prompt_version": "v1.0",
                                "max_tokens": 4000,
                                "temperature": 0.2
                            }
                        ],
                        "completion_criteria": {
                            "required_documents": ["incident_report", "medical_records"],
                            "validation_rules": ["claimant_identity_verified", "employer_confirmed"]
                        }
                    },
                    {
                        "name": "Bind",
                        "description": "Bind the claim to policy and coverage",
                        "required": True,
                        "order": 2,
                        "ai_prompts": [
                            {
                                "name": "coverage_analysis",
                                "description": "Analyze policy coverage and exclusions",
                                "prompt_version": "v1.0",
                                "max_tokens": 3000,
                                "temperature": 0.1
                            }
                        ],
                        "completion_criteria": {
                            "required_documents": ["policy_document", "coverage_summary"],
                            "validation_rules": ["coverage_confirmed", "limits_verified"]
                        }
                    },
                    {
                        "name": "Test",
                        "description": "Test processing with sample data",
                        "required": True,
                        "order": 3,
                        "ai_prompts": [
                            {
                                "name": "risk_assessment",
                                "description": "Assess risk factors and recommend action",
                                "prompt_version": "v1.0",
                                "max_tokens": 5000,
                                "temperature": 0.3
                            }
                        ],
                        "completion_criteria": {
                            "required_documents": ["test_results", "risk_assessment"],
                            "validation_rules": ["accuracy_threshold_met", "risk_acceptable"]
                        }
                    },
                    {
                        "name": "Release",
                        "description": "Release the process for production use",
                        "required": True,
                        "order": 4,
                        "ai_prompts": [
                            {
                                "name": "final_review",
                                "description": "Final review and approval checklist",
                                "prompt_version": "v1.0",
                                "max_tokens": 2000,
                                "temperature": 0.1
                            }
                        ],
                        "completion_criteria": {
                            "required_documents": ["release_checklist", "approval_signoff"],
                            "validation_rules": ["all_checks_passed", "approvals_complete"]
                        }
                    }
                ],
                "metadata": {
                    "category": "insurance",
                    "complexity": "high",
                    "estimated_duration_days": 14,
                    "requires_external_data": True,
                    "data_sources": ["dmv", "credit", "claims_history"]
                },
                "validation_rules": {
                    "min_confidence_threshold": 0.85,
                    "requires_review_below": 0.85,
                    "max_processing_time_hours": 72
                }
            },
            "is_public": True,
            "usage_count": 0
        },
        {
            "name": "Medical Bill Review Workflow",
            "description": "Standardized workflow for reviewing medical bills",
            "config_json": {
                "stages": [
                    {
                        "name": "Plan",
                        "description": "Initial assessment and document gathering",
                        "required": True,
                        "order": 1,
                        "ai_prompts": [
                            {
                                "name": "bill_analysis",
                                "description": "Analyze medical bills for accuracy and compliance",
                                "prompt_version": "v1.0",
                                "max_tokens": 3500,
                                "temperature": 0.2
                            }
                        ],
                        "completion_criteria": {
                            "required_documents": ["medical_bills", "treatment_records"],
                            "validation_rules": ["bills_verified", "treatments_confirmed"]
                        }
                    },
                    {
                        "name": "Bind",
                        "description": "Bind to coverage and policy limits",
                        "required": True,
                        "order": 2,
                        "ai_prompts": [
                            {
                                "name": "coverage_matching",
                                "description": "Match treatments to covered services",
                                "prompt_version": "v1.0",
                                "max_tokens": 2500,
                                "temperature": 0.1
                            }
                        ],
                        "completion_criteria": {
                            "required_documents": ["coverage_matrix", "policy_limits"],
                            "validation_rules": ["coverage_applied", "limits_respected"]
                        }
                    },
                    {
                        "name": "Test",
                        "description": "Test with sample claims",
                        "required": True,
                        "order": 3,
                        "ai_prompts": [
                            {
                                "name": "audit_check",
                                "description": "Audit bills for duplicate charges and errors",
                                "prompt_version": "v1.0",
                                "max_tokens": 4000,
                                "temperature": 0.2
                            }
                        ],
                        "completion_criteria": {
                            "required_documents": ["audit_report", "correction_log"],
                            "validation_rules": ["errors_corrected", "audit_passed"]
                        }
                    },
                    {
                        "name": "Release",
                        "description": "Release for production processing",
                        "required": True,
                        "order": 4,
                        "ai_prompts": [
                            {
                                "name": "compliance_check",
                                "description": "Check regulatory compliance",
                                "prompt_version": "v1.0",
                                "max_tokens": 3000,
                                "temperature": 0.1
                            }
                        ],
                        "completion_criteria": {
                            "required_documents": ["compliance_certificate", "release_approval"],
                            "validation_rules": ["compliant", "approved_for_production"]
                        }
                    }
                ],
                "metadata": {
                    "category": "healthcare",
                    "complexity": "medium",
                    "estimated_duration_days": 7,
                    "requires_external_data": False,
                    "data_sources": []
                },
                "validation_rules": {
                    "min_confidence_threshold": 0.90,
                    "requires_review_below": 0.90,
                    "max_processing_time_hours": 48
                }
            },
            "is_public": True,
            "usage_count": 0
        },
        {
            "name": "Risk Assessment Template",
            "description": "Template for comprehensive risk assessment workflows",
            "config_json": {
                "stages": [
                    {
                        "name": "Plan",
                        "description": "Define risk parameters and data requirements",
                        "required": True,
                        "order": 1,
                        "ai_prompts": [
                            {
                                "name": "risk_parameter_definition",
                                "description": "Define risk parameters and scoring criteria",
                                "prompt_version": "v1.0",
                                "max_tokens": 3000,
                                "temperature": 0.2
                            }
                        ],
                        "completion_criteria": {
                            "required_documents": ["risk_matrix", "scoring_criteria"],
                            "validation_rules": ["parameters_defined", "criteria_established"]
                        }
                    },
                    {
                        "name": "Bind",
                        "description": "Bind to data sources and external APIs",
                        "required": True,
                        "order": 2,
                        "ai_prompts": [
                            {
                                "name": "data_source_integration",
                                "description": "Configure data sources and API connections",
                                "prompt_version": "v1.0",
                                "max_tokens": 3500,
                                "temperature": 0.1
                            }
                        ],
                        "completion_criteria": {
                            "required_documents": ["api_configuration", "data_source_list"],
                            "validation_rules": ["apis_configured", "sources_verified"]
                        }
                    },
                    {
                        "name": "Test",
                        "description": "Test with historical data and edge cases",
                        "required": True,
                        "order": 3,
                        "ai_prompts": [
                            {
                                "name": "risk_scoring_validation",
                                "description": "Validate risk scoring against historical data",
                                "prompt_version": "v1.0",
                                "max_tokens": 4500,
                                "temperature": 0.3
                            }
                        ],
                        "completion_criteria": {
                            "required_documents": ["validation_report", "accuracy_metrics"],
                            "validation_rules": ["accuracy_threshold_met", "edge_cases_handled"]
                        }
                    },
                    {
                        "name": "Release",
                        "description": "Release risk assessment model",
                        "required": True,
                        "order": 4,
                        "ai_prompts": [
                            {
                                "name": "model_deployment_check",
                                "description": "Check model deployment readiness",
                                "prompt_version": "v1.0",
                                "max_tokens": 2000,
                                "temperature": 0.1
                            }
                        ],
                        "completion_criteria": {
                            "required_documents": ["deployment_plan", "monitoring_config"],
                            "validation_rules": ["deployment_ready", "monitoring_active"]
                        }
                    }
                ],
                "metadata": {
                    "category": "risk_management",
                    "complexity": "high",
                    "estimated_duration_days": 21,
                    "requires_external_data": True,
                    "data_sources": ["dmv", "credit", "claims_history", "vehicle_registry"]
                },
                "validation_rules": {
                    "min_confidence_threshold": 0.88,
                    "requires_review_below": 0.88,
                    "max_processing_time_hours": 96
                }
            },
            "is_public": False,
            "usage_count": 0
        }
    ]
    
    templates = []
    for i, template_data in enumerate(templates_data):
        try:
            template = ProcessTemplate(
                name=template_data["name"],
                description=template_data["description"],
                config_json=template_data["config_json"],
                is_public=template_data["is_public"],
                usage_count=template_data["usage_count"],
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            db.add(template)
            db.flush()
            templates.append(template)
            logger.info(f"Created process template: {template.name}")
        except IntegrityError:
            db.rollback()
            logger.warning(f"Template might already exist: {template_data['name']}")
    
    return templates


def main():
    """Main seeding function."""
    db = SessionLocal()
    try:
        logger.info("Starting template seeding...")
        
        # Seed templates
        templates = seed_templates(db)
        
        db.commit()
        
        logger.info(f"Template seeding completed successfully:")
        logger.info(f"  - Templates created: {len(templates)}")
        
    except Exception as e:
        db.rollback()
        logger.error(f"Error during template seeding: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()