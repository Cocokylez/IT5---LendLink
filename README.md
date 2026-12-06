# LendLink: A Web-Based Multi-Lender Loan Management System

## 1. Project Overview

LendLink is a web-based multi-lender loan management system built with Python, Flask, MySQL, and Bootstrap.

## 2. Technology Stack

- Python 3.12
- Flask 3.1.3
- MySQL 8.4.3
- Flask-SQLAlchemy
- SQLAlchemy
- Flask-Migrate and Alembic
- PyMySQL
- Flask-Login
- Flask-WTF
- Bootstrap
- HTML, CSS, and JavaScript

Development tools:
- Visual Studio Code
- Git and GitHub
- Laragon 8.6.1

## 3. Prerequisites

Install the following before setting up the project:

- Python 3.12
- Git
- Visual Studio Code
- Laragon 8.6.1 with MySQL 8.4.3

Make sure Laragon's MySQL server is running on port 3306.

Verify the MySQL version:

```sql
SELECT VERSION();
```

The expected version is MySQL 8.4.3.

## 4. Clone the Repository

```powershell
git clone https://github.com/duenas149628/IT5---LendLink.git
cd IT5---LendLink
```

## 5. Set Up the Python Environment

Create a virtual environment:

```powershell
python -m venv .venv
```

Activate it:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Install project dependencies:

```powershell
python -m pip install -r requirements.txt
```

Install pytest for running tests:

```powershell
python -m pip install pytest
```

Check installed dependencies:

```powershell
python -m pip check
```

## 6. Database Setup

### 6.1 Import the Team Database

Obtain the `lendlink.sql` database dump from the project team.

Import it into the local Laragon MySQL server using an authorized MySQL administrator account.

The dump creates the `lendlink` database and its initial tables.

Verify the imported database:

```sql
USE lendlink;
SHOW TABLES;
SELECT * FROM alembic_version;
```

The imported database is a local starting copy. Each developer normally works with their own local MySQL instance unless the team configures a central database server.

### 6.2 Create the Application Database Account

Using an authorized MySQL administrator account, create a dedicated application account:

```sql
CREATE USER 'lendlink_app'@'127.0.0.1'
IDENTIFIED BY 'REPLACE_WITH_A_STRONG_LOCAL_PASSWORD';

GRANT ALL PRIVILEGES ON lendlink.*
TO 'lendlink_app'@'127.0.0.1';
```

Use the same account credentials in the local `.env` file.

The application account should not receive the SUPER privilege.

### 6.3 Configure Environment Variables

Create a `.env` file in the project root using `.env.example` as a template.

The administrator account must have access to the database server at the configured DB_HOST and DB_PORT.

```env
SECRET_KEY=replace-with-a-random-secret
DB_HOST=127.0.0.1
DB_PORT=3306
DB_NAME=lendlink
DB_USER=lendlink_app
DB_PASSWORD=your-local-database-password
```

Replace the example values with your own local configuration.

Never commit `.env` or share its credentials.

## 7. Database Migrations

The project uses Flask-Migrate and Alembic to manage database schema changes.

Check the current migration revision:

```powershell
python -m flask --app run.py db current
```

Apply available migrations:

```powershell
python -m flask --app run.py db upgrade
```

### Important: MySQL Trigger Privileges

The latest migration creates a MySQL trigger that prevents deletion of original payment records.

When binary logging is enabled and `log_bin_trust_function_creators` is OFF, MySQL may reject trigger creation by the restricted application account.

For this reason:

1. Use an authorized MySQL administrator account to run migrations that create the trigger.
2. Do not grant SUPER privileges to the normal application account.
3. Verify that `trg_payments_prevent_delete` exists after migration.
4. Use the restricted application account for normal Flask application access.

Back up the local database before applying migrations. MySQL may retain schema changes if a migration fails partway through. If an upgrade fails, do not immediately rerun it. Check the database schema and Alembic revision first, then coordinate recovery with the project team.

#### Run migrations using an administrator account (PowerShell)

The administrator account must be able to connect to the MySQL server using the DB_HOST and DB_PORT configured in your .env file.

Temporarily override the database credentials for the current PowerShell session:

```powershell
$env:DB_USER = "your-mysql-admin-account"
$env:DB_PASSWORD = "your-admin-password"
```

Replace the example password with the local administrator account's password. If the local root account has no password, use an empty value:

```powershell
$env:DB_PASSWORD = ""
```

Run the migration:

```powershell
python -m flask --app run.py db upgrade
```

After the migration succeeds, remove the temporary overrides so Flask uses the credentials in `.env` again:

```powershell
Remove-Item Env:DB_USER
Remove-Item Env:DB_PASSWORD
```

Do not share or commit actual database passwords.

#### Verify the payment deletion trigger

Run this in the MySQL command line:

```sql
SHOW TRIGGERS LIKE 'payments';
```

The expected trigger is:

`trg_payments_prevent_delete`

It prevents deletion of original payment records. Use the payment reversal process to correct payment records instead of deleting them.

## 8. Run the Application

Start the Flask application:

```powershell
python run.py
```

The development server will display its local address in the terminal.

## 9. Run Tests

Install pytest if it is not already installed:

```powershell
python -m pip install pytest
```

Run the complete test suite:

```powershell
python -m pytest -v
```

## 10. Important Database Rules

The database enforces integrity rules including:

- User roles are limited to borrower and owner.
- Loan principal and term must be positive.
- Monthly interest rates cannot be negative.
- Installment amounts and statuses must be valid.
- Payment, disbursement, and allocation amounts must be positive.
- Installment numbers must be unique within a loan.
- A loan cannot have duplicate disbursement records.
- Payment allocations must reference a payment and installment belonging to the same loan.
- Original payment records cannot be deleted.
- Payment corrections use reversal records instead of deleting the original payment.
- Lender management requires both the owner role and ownership of the specific lender.

## 11. Git and Security Guidelines

Before committing changes:

```powershell
git status
```

Do not commit:

- `.env`
- `.venv/`
- Database passwords or secret keys
- Local database backups
- Local SQL dump files

Follow the team's branch and review procedures before pushing shared changes.