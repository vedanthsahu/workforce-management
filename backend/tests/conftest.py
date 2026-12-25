"""Dummy settings, so tests can import the whole app without a .env file.

They always replace real values: a test must never reach a real service.
"""

import os

os.environ.update(
    {
        "DB_HOST": "db.invalid",
        "DB_NAME": "seatbook_unit_tests",
        "DB_USER": "test",
        "DB_PASSWORD": "test",
        "JWT_SECRET": "unit-test-secret-with-more-than-32-characters",
        "CLIENT_ID": "test-client",
        "CLIENT_SECRET": "test-client-secret",
        "TENANT_ID": "test-tenant",
        "REDIRECT_URI": "http://localhost:8000/auth/callback",
        "FRONTEND_URL": "http://localhost:3000",
        "AWS_REGION": "us-east-1",
        "AWS_S3_BUCKET_NAME": "test-bucket",
        "AWS_S3_PUBLIC_BASE_URL": "https://files.example.com",
        "AWS_SES_SENDER_EMAIL": "noreply@example.com",
    }
)
