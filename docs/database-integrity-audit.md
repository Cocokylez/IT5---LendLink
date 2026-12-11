# LendLink Database Integrity Audit

**Audit date:** December 11, 2026  
**Branch:** `feature/database-final-audit`  
**Migration revision:** `3c6a5bf8e96c`  
**Target database:** `lendlink_migration_audit_retry`  
**Database server:** MySQL 8.4.3 (Laragon)  
**Audit status:** Synthetic integrity tests and owner-side runtime workflow audit completed; final documentation review pending.

## 1. Audit Scope

This audit verifies database constraints, referential integrity, uniqueness rules, payment allocation consistency, payment reversal behavior, and payment deletion protection.

All synthetic integrity tests described in Sections 2 through 5 were performed exclusively against the isolated database:

`lendlink_migration_audit_retry`

The normal development database (`lendlink`) and the original audit database (`lendlink_migration_audit`) were not used for these synthetic tests.

## 2. Preflight Verification

The following checks were completed before running the synthetic tests:

| Check | Result |
|---|---|
| Selected database | `lendlink_migration_audit_retry` |
| Authenticated database account | `root@localhost` |
| MySQL server version | 8.4.3 |
| Foreign key checks | Enabled (`1`) |
| Enforced CHECK constraints | 18 of 18 |
| Payment deletion trigger | `trg_payments_prevent_delete` present |
| Initial application table records | All zero |

The server identity and selected database were verified before testing.

## 3. Migration Verification

Seven migrations were successfully applied to the isolated retry database.

| Revision | Migration |
|---|---|
| `6fd960a39aed` | Create initial user and lender models |
| `6222bb56843b` | Add loan repayment and payment models |
| `a4bd23525b39` | Add lender staff membership |
| `d98452e3955f` | Remove unused lender staff membership |
| `da045dd63302` | Add database integrity constraints and payment reversals |
| `b181bdf90d72` | Add loan offerings and loan offering relationship |
| `3c6a5bf8e96c` | Add loan application submission key |

Verification results:

- `flask db current`: `3c6a5bf8e96c`
- `flask db heads`: `3c6a5bf8e96c`
- `flask db check`: No new upgrade operations detected.
- Total tables: 11, including `alembic_version` and 10 application tables.

## 4. Synthetic Integrity Test Results

**Result: 33 checks passed.**

This total consists of two valid control tests and 31 expected rejection tests.

### 4.1 Valid control tests

| Test | Expected result | Actual result |
|---|---|---|
| Valid same-loan payment allocation | Insert succeeds | Passed |
| Valid payment reversal | Insert succeeds | Passed |

### 4.2 Expected rejection tests

| Test | Expected result | Actual result |
|---|---|---|
| Invalid user role | CHECK violation | MySQL 3819; `ck_users_valid_role` |
| Borrower profile with nonexistent user | FK violation | MySQL 1452; `borrower_profiles_ibfk_1` |
| Lender with nonexistent owner | FK violation | MySQL 1452; `lenders_ibfk_1` |
| Zero loan principal | CHECK violation | MySQL 3819; `ck_loans_principal_positive` |
| Negative loan interest | CHECK violation | MySQL 3819; `ck_loans_interest_nonnegative` |
| Zero loan term | CHECK violation | MySQL 3819; `ck_loans_term_positive` |
| Invalid loan status | CHECK violation | MySQL 3819; `ck_loans_valid_status` |
| Loan with nonexistent borrower profile | FK violation | MySQL 1452; `loans_ibfk_1` |
| Loan with nonexistent lender | FK violation | MySQL 1452; `loans_ibfk_2` |
| Duplicate application submission key | Unique violation | MySQL 1062; `uq_loans_application_submission_key` |
| Zero offering minimum | CHECK violation | MySQL 3819; `ck_loan_offerings_min_amount_positive` |
| Negative offering interest | CHECK violation | MySQL 3819; `ck_loan_offerings_interest_nonnegative` |
| Zero offering minimum term | CHECK violation | MySQL 3819; `ck_loan_offerings_min_term_positive` |
| Invalid offering amount range | CHECK violation | MySQL 3819; `ck_loan_offerings_valid_amount_range` |
| Invalid offering term range | CHECK violation | MySQL 3819; `ck_loan_offerings_valid_term_range` |
| Zero installment amount due | CHECK violation | MySQL 3819; `ck_installments_amount_due_positive` |
| Negative installment amount paid | CHECK violation | MySQL 3819; `ck_installments_amount_paid_nonnegative` |
| Installment paid above amount due | CHECK violation | MySQL 3819; `ck_installments_amount_paid_lte_due` |
| Zero installment number | CHECK violation | MySQL 3819; `ck_installments_number_positive` |
| Invalid installment status | CHECK violation | MySQL 3819; `ck_installments_valid_status` |
| Duplicate installment number within loan | Unique violation | MySQL 1062; `uq_installment_loan_number` |
| Installment with nonexistent loan | FK violation | MySQL 1452; `installments_ibfk_1` |
| Zero payment amount | CHECK violation | MySQL 3819; `ck_payments_amount_positive` |
| Negative payment amount | CHECK violation | MySQL 3819; `ck_payments_amount_positive` |
| Payment with nonexistent loan | FK violation | MySQL 1452; `payments_ibfk_1` |
| Payment with nonexistent recording user | FK violation | MySQL 1452; `payments_ibfk_2` |
| Zero disbursement amount | CHECK violation | MySQL 3819; `ck_disbursements_amount_positive` |
| Zero allocation amount | CHECK violation | MySQL 3819; `ck_payment_allocations_amount_positive` |
| Cross-loan payment allocation | Composite FK violation | MySQL 1452; `fk_payment_allocations_installment_loan` |
| Duplicate reversal for same payment | Unique violation | MySQL 1062; unique `payment_id` |
| Payment deletion | Trigger rejection | MySQL 1644; `trg_payments_prevent_delete` |

### 4.3 Payment deletion protection

The deletion test confirmed that the trigger rejects deletion with the message:

`Payments cannot be deleted; use a reversal.`

A follow-up assertion confirmed that the payment and its allocation remained present after the rejected deletion.

### 4.4 MySQL error code reference

| Code | Meaning |
|---|---|
| 3819 | CHECK constraint violation |
| 1452 | Foreign key constraint violation |
| 1062 | Duplicate unique key |
| 1644 | Trigger-raised application error |

## 5. Cleanup and Rollback Verification

The test suite used synthetic records, savepoints for negative tests, and a full transaction rollback.

After testing, all 10 application tables were verified to contain zero records:

- `users`
- `lenders`
- `borrower_profiles`
- `loan_offerings`
- `loans`
- `installments`
- `disbursements`
- `payments`
- `payment_allocations`
- `payment_reversals`

**Cleanup result:** All application tables empty.

The temporary root database connection was closed. No synthetic records remain.

## 6. Outstanding Access Limitation

An attempt to connect to the isolated retry database using the restricted `lendlink_app` account returned:

`MySQL error 1044: Access denied for user 'lendlink_app'@'127.0.0.1' to database 'lendlink_migration_audit_retry'.`

The approved synthetic tests were therefore performed using the temporary root connection method.

**Important:** Successful root testing does not establish that the restricted application account has the required permissions. Restricted-account verification remains outstanding.

An earlier restricted-account migration attempt also encountered MySQL error 1419 when creating the payment deletion trigger under the existing binary logging configuration. No global MySQL settings were changed.

## 7. Schema and Application-Level Review

The existing SQLAlchemy models and application services were reviewed against the current architectural decisions confirmed by the team lead.

| Review item | Finding | Assessment |
|---|---|---|
| Lender status | Application queries for available lenders and offerings require `Lender.status == "approved"`. No database CHECK restricts the allowed status values. | Existing application-level filtering confirmed. |
| Installment status | The payment service recalculates installment status through `determine_installment_status()`. The database validates allowed status values but does not enforce consistency between status and amount paid. | Existing application-level calculation confirmed. |
| Disbursement amount | `record_disbursement()` requires the disbursement amount to equal the approved loan principal. | Existing application-level business rule confirmed. |
| Interest rate upper limit | `MAX_RATE` is `999.9999`, matching the maximum representable value of `DECIMAL(7,4)`. No separate database upper-bound CHECK exists. | Existing application validation and column precision confirmed. |
| Offering timestamp | `LoanOffering.updated_at` uses SQLAlchemy `onupdate`, and the offering service updates records through SQLAlchemy. | Existing application-level timestamp handling confirmed. |

These findings do not establish confirmed integrity defects. The team lead instructed that the existing combination of database constraints and application-level validation must be retained. No additional constraints, triggers, foreign keys, or migrations are authorized solely to duplicate application-level rules.

### 7.1 Approved Roles and Feature Scope

The team lead confirmed that the current approved implementation uses two application roles:

- Borrower
- Lender Owner

The original four-role architecture was simplified during development. Lender Staff functionality is intentionally excluded. The final Platform Administrator decision remains part of the team lead's lender provisioning assignment.

Lender provisioning and approval are also assigned to the team lead and remain pending final implementation. The team lead will determine whether provisioning uses an authorized CLI workflow or a dedicated administrator module.

Accordingly:

- No additional user roles or changes to the users model are authorized.
- No lender staff table, membership model, staff account management, or staff authorization should be introduced.
- No administrator routes, lender approval functionality, or related database changes should be implemented independently.
- Any revisions to the original proposal will be coordinated separately by the team lead.

No application code, models, migrations, or business rules were changed during this review.
## 8. Scope and Change Control

During this audit:

- No application source files were modified.
- No migration files were modified.
- No `.env` credentials were changed.
- No permanent database grants, authentication plugins, or global MySQL settings were changed. For the separate owner-side runtime workflow audit, a temporary schema-specific SELECT, INSERT, and UPDATE grant was added for `lendlink_app` and subsequently revoked. All pre-existing grants remained unchanged.
- The normal development database and original audit database were left untouched.
- The synthetic integrity tests in Sections 2 through 5 were restricted to `lendlink_migration_audit_retry`. The separate owner-side runtime workflow audit used `lendlink_owner_workflow_test_20261210`.

## 9. Conclusion and Next Steps

The isolated database passed all 33 synthetic integrity checks. This total consists of two valid control tests and 31 expected rejection tests. CHECK constraints, foreign keys, unique constraints, composite payment-allocation relationships, payment reversal behavior, and payment deletion protection behaved as expected.

All synthetic records were rolled back, and all 10 application tables were verified empty after testing. The temporary root connection was closed.

The application-level review confirmed the existing validation mechanisms for lender filtering, installment status calculation, disbursement amounts, loan offering limits, and timestamp updates. These mechanisms will remain unchanged unless a concrete integrity vulnerability is demonstrated and approved for correction.

The current two-role architecture and exclusion of Lender Staff are intentional decisions confirmed by the team lead. Lender provisioning and approval remain assigned to the team lead.

The following tasks remain outstanding:

1. Submit the completed database integrity and runtime workflow evidence for team review.
2. Complete the backup and restoration audit, if it remains within the team's assigned scope.
3. Verify actual lender registration and admin approval separately when that feature is ready.
4. Complete final documentation review and pull request preparation.

No application source files, database models, existing migrations, credentials, permanent database grants, authentication plugins, or global MySQL settings were modified during this audit. The temporary schema-specific grant for the owner-side runtime audit was revoked after testing, and all pre-existing grants remained unchanged.


## 10. Owner-Side Runtime Workflow Audit

**Audit date:** December 10, 2026  
**Disposable database:** `lendlink_owner_workflow_test_20261210`  
**Final migration revision:** `3c6a5bf8e96c`  
**Database server:** MySQL 8.4.3  
**Runtime account:** `lendlink_app`@`127.0.0.1`

### 10.1 Test Setup

A fresh disposable database was created for the owner-side runtime workflow audit. All seven existing migrations were successfully applied using the local MySQL administrator account.

The resulting schema was verified at revision `3c6a5bf8e96c` and contained 11 tables.

A synthetic owner was created using the application's `create-owner` Flask CLI command.

One synthetic lender was inserted as authorized test setup with:
- `status="approved"`
- `owner_user_id` set to the synthetic owner's ID.

**Lender approval was seeded test setup. It was not an actual lender registration or admin approval workflow test.**

### 10.2 Restricted Runtime Account

A temporary schema-specific grant of `SELECT`, `INSERT`, and `UPDATE` was applied to `lendlink_app`@`127.0.0.1` on the disposable workflow database.

The Flask application successfully connected using that account. The owner-side runtime workflows were then exercised using the application's actual routes and services.

No additional database permissions were required for the tested workflows.

### 10.3 Runtime Workflow Results

| Workflow | Result |
|---|---|
| Create loan offering through owner workflow | Passed |
| Register synthetic borrower through application | Passed |
| Borrower sign-in | Passed |
| View offering and generate application preview | Passed |
| Confirm and submit loan application | Passed |
| Owner sign-in | Passed |
| Approve loan application | Passed |
| Disburse approved loan | Passed |
| Record borrower payment | Passed |
| Verify installment update and outstanding balance | Passed |

The synthetic loan used a principal of `1000.00`, a monthly interest rate of `0`, and a one-month term.

### 10.4 Payment Verification

The owner recorded a synthetic payment of `500.00` against the `1000.00` loan.

| Verification | Result |
|---|---:|
| Original principal | 1000.00 |
| Payment recorded | 500.00 |
| Installment amount due | 1000.00 |
| Installment amount paid | 500.00 |
| Outstanding balance | 500.00 |
| Loan status | `active` |
| Installment status | `upcoming` |

The installment remained `upcoming` because its due date was still in the future. This matches the existing `determine_installment_status()` application logic. The test did not introduce a partial-payment status or change the existing status rules.

### 10.5 Scope Limitations

The lender was seeded with approved status solely to enable testing of the owner-side loan workflows.

Actual lender registration, lender provisioning, and admin approval were not tested. The team lead confirmed that these workflows will be verified separately when the relevant feature is ready.

### 10.6 Cleanup

After recording the results:
- The temporary `SELECT`, `INSERT`, and `UPDATE` grant on the disposable workflow database was revoked.
- The remaining `lendlink_app` grants were inspected and matched the previously recorded grants.
- The disposable workflow database was dropped.
- A follow-up query confirmed that the disposable database no longer existed.
- Existing databases and pre-existing grants were preserved.

**Runtime workflow audit result:** All tested owner-side runtime workflows passed. The temporary grant and disposable database were successfully cleaned up.
