"""Package setup for the Agentic Fund Platform."""

from setuptools import find_packages, setup

setup(
    name="fund-platform",
    version="1.0.0",
    packages=find_packages(),
    python_requires=">=3.11",
    install_requires=[
        "anthropic>=0.40.0",
        "fastapi>=0.115.0",
        "uvicorn[standard]>=0.32.0",
        "pydantic>=2.10.0",
        "pydantic-settings>=2.7.0",
        "sqlalchemy>=2.0.36",
        "yfinance>=0.2.50",
        "pandas>=2.2.0",
        "numpy>=2.0.0",
        "scipy>=1.14.0",
        "httpx>=0.28.0",
        "python-dotenv>=1.0.0",
        "rich>=13.9.0",
        "typer>=0.15.0",
        "loguru>=0.7.3",
        "apscheduler>=3.10.0",
        "tenacity>=9.0.0",
    ],
    entry_points={
        "console_scripts": [
            "fund=main:main",
        ],
    },
)
