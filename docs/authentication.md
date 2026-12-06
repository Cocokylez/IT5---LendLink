# Authentication

## Accounts
- Public registration at `/register` always creates a borrower.
- There are no staff accounts.
- There is no public owner registration.

## Create a lender owner
Run from the project root, with `.venv` active and `.env` configured:

```
flask --app run create-owner
```

Enter the owner's email, then the password twice (8 to 128 characters).
The password is hidden. Never put it in a file, chat or commit.

An existing account is never changed or promoted.
This command does not create a lender record.

## Tests
Install `requirements.txt` and `pytest`, then run `python -m pytest`.
