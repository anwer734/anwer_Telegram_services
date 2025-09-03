# Overview

This is a Telegram bot monitoring system built with Python that allows users to manage multiple Telegram accounts and monitor messages across groups. The application consists of two main components: a modern web interface built with FastAPI for account management, and a specialized monitoring bot (Anwer Bot) that watches for specific keywords in Telegram groups and sends alerts. The system supports multiple users, provides real-time monitoring, data export capabilities, and is designed to run continuously on cloud servers.

# User Preferences

Preferred communication style: Simple, everyday language.

# System Architecture

## Web Framework Architecture
The application uses a dual-framework approach:
- **FastAPI**: Main web application framework for modern async operations and API endpoints
- **Flask**: Legacy support component used in the server module for basic health checks

## Database Layer  
- **SQLAlchemy ORM**: Database abstraction layer with support for multiple database backends
- **SQLite**: Default local database for development (configured to support PostgreSQL for production via DATABASE_URL environment variable)
- **Models**: User accounts, activity logs, and session management with proper relationships and foreign keys

## Telegram Integration
- **Telethon**: Primary library for Telegram API interactions, handling authentication, session management, and message monitoring
- **Session Management**: File-based session storage in dedicated sessions directory
- **Multi-account Support**: Each user can manage multiple Telegram accounts with individual API credentials

## Authentication & Session Management
- **Session-based Authentication**: Uses FastAPI's session middleware for user state management
- **API Credentials Management**: Users provide their own Telegram API ID and Hash from my.telegram.org
- **Account Isolation**: Each user's accounts and data are properly isolated

## Frontend Architecture
- **Server-side Rendering**: Jinja2 templates with Bootstrap 5 RTL for Arabic language support
- **Progressive Enhancement**: JavaScript layer for dynamic interactions and real-time updates
- **Responsive Design**: Mobile-first approach with Arabic language optimization

## Monitoring System (Anwer Bot)
- **Keyword Monitoring**: Real-time scanning of messages across all groups for specified keywords
- **Alert System**: Instant notifications sent to private conversations when keywords are detected
- **Data Export**: Built-in functionality to export monitoring data and alerts
- **Health Monitoring**: Connection health checks and automatic reconnection handling

## Deployment Architecture
- **Cloud-Ready**: Configured for deployment on Render, Heroku, and similar platforms
- **Environment Configuration**: Proper environment variable handling for production settings
- **Port Management**: Dynamic port assignment for cloud deployment compatibility
- **Process Management**: Proper signal handling and graceful shutdown procedures

# External Dependencies

## Core Framework Dependencies
- **FastAPI (>=0.116.1)**: Main web framework for API and web interface
- **Flask (>=3.1.2)**: Legacy web framework component
- **Uvicorn (>=0.35.0)**: ASGI server for FastAPI application
- **Gunicorn**: WSGI server for production deployment

## Database & ORM
- **SQLAlchemy**: Database ORM and connection management
- **psycopg2-binary**: PostgreSQL adapter for production database connectivity

## Telegram Integration
- **Telethon (>=1.40.0)**: Telegram API client library for bot functionality and account management

## Template & Web Technologies
- **Jinja2 (>=3.1.0)**: Template engine for server-side rendering
- **python-multipart (>=0.0.20)**: Form data parsing for file uploads and form submissions

## Validation & Utilities
- **Pydantic**: Data validation and settings management
- **email_validator**: Email validation utilities
- **Starlette**: Low-level web framework components used by FastAPI

## Development & Logging
- **asyncio**: Built-in Python async library for concurrent operations
- **logging**: Built-in Python logging system
- **pathlib**: Modern Python path handling utilities

## Cloud Platform Integration
- **Runtime**: Python 3.11.0 specified in runtime.txt for platform compatibility
- **Environment Variables**: Support for DATABASE_URL, PORT, HOST, and other deployment-specific configurations