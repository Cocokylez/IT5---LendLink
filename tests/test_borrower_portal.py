import pytest
from datetime import datetime, timedelta, timezone
from flask import template_rendered

from urllib.parse import urlsplit
from decimal import Decimal

from app.models import (
    User,
    BorrowerProfile,
    Loan,
    Installment,
    Lender,
    LoanOffering,
)




def login_as(client, user_id):
    with client.session_transaction() as flask_session:
        flask_session["_user_id"] = str(user_id)
        flask_session["_fresh"] = True


def test_guest_cannot_access_borrower_dashboard(app):
    client = app.test_client()

    response = client.get("/borrower/")

    assert response.status_code == 302
    assert urlsplit(response.location).path == "/login"


def test_active_borrower_can_access_dashboard(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    borrower = session.get(
        BorrowerProfile,
        loan.borrower_profile_id,
    )

    client = app.test_client()
    login_as(client, borrower.user_id)

    response = client.get("/borrower/")

    assert response.status_code == 200
    assert b"Borrower Dashboard" in response.data
    assert b"Test Borrower" in response.data


def test_owner_cannot_access_borrower_dashboard(
    app, active_loan
):
    client = app.test_client()
    login_as(client, active_loan["owner_user_id"])

    response = client.get("/borrower/")

    assert response.status_code == 403


def test_inactive_borrower_cannot_access_dashboard(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    borrower = session.get(
        BorrowerProfile,
        loan.borrower_profile_id,
    )

    user = session.get(User, borrower.user_id)
    user.is_active = False
    session.commit()

    client = app.test_client()
    login_as(client, user.id)

    response = client.get("/borrower/")

    assert response.status_code in (302, 403)


def test_borrower_without_profile_cannot_access_dashboard(
    app, session
):
    user = User(
        email="no-profile@example.com",
        role=User.ROLE_BORROWER,
    )
    user.set_password("test-password")

    session.add(user)
    session.commit()

    client = app.test_client()
    login_as(client, user.id)

    response = client.get("/borrower/")

    assert response.status_code == 403





def test_dashboard_displays_borrower_profile(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    borrower = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    borrower.phone = "09123456789"
    borrower.address = "Test Address"
    session.commit()

    client = app.test_client()
    login_as(client, borrower.user_id)

    response = client.get("/borrower/")

    assert response.status_code == 200
    assert b"My Profile" in response.data
    assert b"Test Borrower" in response.data
    assert b"borrower@example.com" in response.data
    assert b"09123456789" in response.data
    assert b"Test Address" in response.data



def test_dashboard_financial_summary(
    app, session, active_loan, pending_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    borrower = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    today = datetime.now(
        timezone(timedelta(hours=8))
    ).date()

    for installment_id in active_loan["installment_ids"]:
        installment = session.get(
            Installment, installment_id
        )
        installment.due_date = today - timedelta(days=1)

    installment = session.get(
        Installment, active_loan["installment_ids"][0]
    )

    installment.amount_paid = Decimal("250.00")
    session.commit()

    captured = []

    def record_template(sender, template, context, **extra):
        captured.append(context)

    client = app.test_client()
    login_as(client, borrower.user_id)

    with template_rendered.connected_to(record_template, app):
        response = client.get("/borrower/")

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert len(captured) == 1

    context = captured[0]

    assert context["active_loan_count"] == 1
    assert context["pending_count"] == 1
    assert context["overdue_installment_count"] == 3
    assert context["outstanding_balance"] == Decimal("2750.00")

    assert "Financial Overview" in html
    assert "Active Loans" in html
    assert "Pending Applications" in html
    assert "Outstanding Balance" in html
    assert "Overdue Installments" in html
    assert "₱2,750.00" in html
    assert "Borrower has an existing active loan." in html



def test_dashboard_empty_state(app, session):
    user = User(
        email="empty-borrower@example.com",
        role=User.ROLE_BORROWER,
    )
    user.set_password("test-password")

    session.add(user)
    session.flush()

    profile = BorrowerProfile(
        user_id=user.id,
        first_name="New",
        last_name="Borrower",
    )

    session.add(profile)
    session.commit()

    client = app.test_client()
    login_as(client, user.id)

    response = client.get("/borrower/")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "New Borrower" in html
    assert "Not provided" in html
    assert "₱0.00" in html
    assert (
        "No active loan or overdue installment warnings."
        in html
    )


def test_dashboard_isolates_borrower_data(
    app, session, active_loan, pending_loan
):
    other_user = User(
        email="other-borrower@example.com",
        role=User.ROLE_BORROWER,
    )
    other_user.set_password("test-password")

    session.add(other_user)
    session.flush()

    other_profile = BorrowerProfile(
        user_id=other_user.id,
        first_name="Other",
        last_name="Borrower",
    )

    session.add(other_profile)
    session.commit()

    captured = []

    def record_template(sender, template, context, **extra):
        captured.append(context)

    client = app.test_client()
    login_as(client, other_user.id)

    with template_rendered.connected_to(record_template, app):
        response = client.get("/borrower/")

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert len(captured) == 1

    context = captured[0]

    assert context["active_loan_count"] == 0
    assert context["pending_count"] == 0
    assert context["overdue_installment_count"] == 0
    assert context["outstanding_balance"] == Decimal("0.00")
    assert context["warnings"] == []

    assert "Other Borrower" in html
    assert "other-borrower@example.com" in html

    assert "Test Borrower" not in html
    assert "borrower@example.com" not in html.replace(
        "other-borrower@example.com", ""
    )

    assert "₱0.00" in html
    assert "₱3,000.00" not in html
    assert "Borrower has an existing active loan." not in html





def test_guest_cannot_access_available_lenders(app):
    client = app.test_client()

    response = client.get("/borrower/lenders")

    assert response.status_code == 302
    assert urlsplit(response.location).path == "/login"


def test_owner_cannot_access_available_lenders(
    app, session, active_loan
):
    client = app.test_client()
    login_as(client, active_loan["owner_user_id"])

    response = client.get("/borrower/lenders")

    assert response.status_code == 403


def test_active_borrower_can_access_available_lenders(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    client = app.test_client()
    login_as(client, profile.user_id)

    response = client.get("/borrower/lenders")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Available Lenders" in html
    assert "Test Lender" in html
    assert "Approved Lender" in html


def test_available_lenders_filters_and_sorts_records(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )
    owner_id = active_loan["owner_user_id"]

    session.add_all([
        Lender(
            name="Alpha Lending",
            description="Alpha lender description.",
            status="approved",
            owner_user_id=owner_id,
        ),
        Lender(
            name="Zulu Lending",
            status="approved",
            owner_user_id=owner_id,
        ),
        Lender(
            name="Pending Lending",
            status="pending",
            owner_user_id=owner_id,
        ),
        Lender(
            name="Rejected Lending",
            status="rejected",
            owner_user_id=owner_id,
        ),
    ])
    session.commit()

    client = app.test_client()
    login_as(client, profile.user_id)

    response = client.get("/borrower/lenders")
    html = response.get_data(as_text=True)

    assert response.status_code == 200

    assert "Alpha Lending" in html
    assert "Test Lender" in html
    assert "Zulu Lending" in html

    assert "Pending Lending" not in html
    assert "Rejected Lending" not in html

    assert "Alpha lender description." in html
    assert "No description available." in html

    assert (
        html.index("Alpha Lending")
        < html.index("Test Lender")
        < html.index("Zulu Lending")
    )


def test_available_lenders_empty_state(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    lender = session.get(Lender, loan.lender_id)
    lender.status = "pending"
    session.commit()

    client = app.test_client()
    login_as(client, profile.user_id)

    response = client.get("/borrower/lenders")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "No approved lenders are available" in html
    assert "Test Lender" not in html





def test_guest_cannot_access_available_offerings(app):
    client = app.test_client()

    response = client.get("/borrower/offerings")

    assert response.status_code == 302
    assert urlsplit(response.location).path == "/login"


def test_owner_cannot_access_available_offerings(
    app, session, active_loan
):
    client = app.test_client()
    login_as(client, active_loan["owner_user_id"])

    response = client.get("/borrower/offerings")

    assert response.status_code == 403


def test_available_offerings_displays_financial_terms(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    offering = LoanOffering(
        lender_id=loan.lender_id,
        name="Personal Loan",
        description="Personal loan for qualified borrowers.",
        minimum_amount=Decimal("5000.00"),
        maximum_amount=Decimal("50000.00"),
        monthly_interest_rate=Decimal("2.1250"),
        minimum_term_months=3,
        maximum_term_months=12,
        is_active=True,
    )

    session.add(offering)
    session.commit()

    client = app.test_client()
    login_as(client, profile.user_id)

    response = client.get("/borrower/offerings")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Available Loan Offerings" in html
    assert "Personal Loan" in html
    assert "Test Lender" in html
    assert "Personal loan for qualified borrowers." in html
    assert "₱5,000.00" in html
    assert "₱50,000.00" in html
    assert "2.1250%" in html
    assert "Flat Monthly Interest Rate:" in html
    assert "Repayment Term:" in html
    assert "3 - 12 months" in " ".join(html.split())


def test_available_offerings_empty_state(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    client = app.test_client()
    login_as(client, profile.user_id)

    response = client.get("/borrower/offerings")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "No available loan offerings" in html





def test_available_offerings_filters_visibility_and_lender(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )
    owner_id = active_loan["owner_user_id"]

    other_lender = Lender(
        name="Other Approved Lender",
        status="approved",
        owner_user_id=owner_id,
    )

    pending_lender = Lender(
        name="Pending Lender",
        status="pending",
        owner_user_id=owner_id,
    )

    rejected_lender = Lender(
        name="Rejected Lender",
        status="rejected",
        owner_user_id=owner_id,
    )

    session.add_all([
        other_lender,
        pending_lender,
        rejected_lender,
    ])
    session.flush()

    def make_offering(lender_id, name, is_active=True):
        return LoanOffering(
            lender_id=lender_id,
            name=name,
            minimum_amount=Decimal("5000.00"),
            maximum_amount=Decimal("50000.00"),
            monthly_interest_rate=Decimal("2.0000"),
            minimum_term_months=3,
            maximum_term_months=12,
            is_active=is_active,
        )

    session.add_all([
        make_offering(
            loan.lender_id, "Visible Personal Loan"
        ),
        make_offering(
            loan.lender_id, "Hidden Inactive Loan", False
        ),
        make_offering(
            other_lender.id, "Visible Business Loan"
        ),
        make_offering(
            pending_lender.id, "Hidden Pending Loan"
        ),
        make_offering(
            rejected_lender.id, "Hidden Rejected Loan"
        ),
    ])

    session.commit()

    client = app.test_client()
    login_as(client, profile.user_id)

    response = client.get("/borrower/offerings")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Visible Personal Loan" in html
    assert "Visible Business Loan" in html
    assert "Hidden Inactive Loan" not in html
    assert "Hidden Pending Loan" not in html
    assert "Hidden Rejected Loan" not in html

    response = client.get(
        f"/borrower/offerings?lender_id={loan.lender_id}"
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Showing loan offerings from Test Lender." in html
    assert "Visible Personal Loan" in html
    assert "Visible Business Loan" not in html
    assert "Hidden Inactive Loan" not in html
    assert "Hidden Pending Loan" not in html
    assert "Hidden Rejected Loan" not in html





def test_available_offerings_rejects_invalid_lender_ids(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    client = app.test_client()
    login_as(client, profile.user_id)

    for invalid_id in (
        "",
        "abc",
        "0",
        "-1",
        "1.5",
        "2147483648",
    ):
        response = client.get(
            f"/borrower/offerings?lender_id={invalid_id}"
        )

        assert response.status_code == 400, invalid_id


def test_available_offerings_rejects_unavailable_lenders(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    pending_lender = Lender(
        name="Unavailable Pending Lender",
        status="pending",
        owner_user_id=active_loan["owner_user_id"],
    )

    rejected_lender = Lender(
        name="Unavailable Rejected Lender",
        status="rejected",
        owner_user_id=active_loan["owner_user_id"],
    )

    session.add_all([
        pending_lender,
        rejected_lender,
    ])
    session.commit()

    client = app.test_client()
    login_as(client, profile.user_id)

    for lender_id in (
        pending_lender.id,
        rejected_lender.id,
        2147483647,
    ):
        response = client.get(
            f"/borrower/offerings?lender_id={lender_id}"
        )

        assert response.status_code == 404, lender_id





def test_borrower_navigation_links(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    client = app.test_client()
    login_as(client, profile.user_id)

    response = client.get("/borrower/")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'href="/borrower/lenders"' in html
    assert 'href="/borrower/offerings"' in html
    assert "Browse Available Lenders" in html
    assert "Browse Loan Offerings" in html

    response = client.get("/borrower/lenders")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "View Loan Offerings" in html
    assert (
        f'href="/borrower/offerings?lender_id={loan.lender_id}"'
        in html
    )

    response = client.get(
        f"/borrower/offerings?lender_id={loan.lender_id}"
    )

    assert response.status_code == 200



def test_guest_cannot_access_offering_details(app):
    client = app.test_client()

    response = client.get("/borrower/offerings/1")

    assert response.status_code == 302
    assert urlsplit(response.location).path == "/login"



def test_owner_cannot_access_offering_details(
    app, active_loan
):
    client = app.test_client()

    login_as(client, active_loan["owner_user_id"])

    response = client.get("/borrower/offerings/1")

    assert response.status_code == 403



def test_offering_details_displays_financial_terms(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    offering = LoanOffering(
        lender_id=loan.lender_id,
        name="Personal Loan",
        description="Personal loan for financial needs.",
        minimum_amount=Decimal("5000.00"),
        maximum_amount=Decimal("50000.00"),
        monthly_interest_rate=Decimal("2.1250"),
        minimum_term_months=3,
        maximum_term_months=12,
        is_active=True,
    )

    session.add(offering)
    session.commit()

    client = app.test_client()
    login_as(client, profile.user_id)

    response = client.get(
        f"/borrower/offerings/{offering.id}"
    )

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Loan Offering Details" in html
    assert "Personal Loan" in html
    assert "Test Lender" in html
    assert "Personal loan for financial needs." in html
    assert "₱5,000.00" in html
    assert "₱50,000.00" in html
    assert "2.1250%" in html
    assert "3 months" in html
    assert "12 months" in html



def test_offering_details_description_fallback(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    offering = LoanOffering(
        lender_id=loan.lender_id,
        name="Emergency Loan",
        description=None,
        minimum_amount=Decimal("1000.00"),
        maximum_amount=Decimal("10000.00"),
        monthly_interest_rate=Decimal("2.0000"),
        minimum_term_months=3,
        maximum_term_months=6,
        is_active=True,
    )

    session.add(offering)
    session.commit()

    client = app.test_client()
    login_as(client, profile.user_id)

    response = client.get(
        f"/borrower/offerings/{offering.id}"
    )

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Emergency Loan" in html
    assert "No description available." in html





def test_offering_details_rejects_inactive_offering(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    offering = LoanOffering(
        lender_id=loan.lender_id,
        name="Inactive Loan",
        description="Unavailable loan offering.",
        minimum_amount=Decimal("1000.00"),
        maximum_amount=Decimal("10000.00"),
        monthly_interest_rate=Decimal("2.0000"),
        minimum_term_months=3,
        maximum_term_months=6,
        is_active=False,
    )

    session.add(offering)
    session.commit()

    client = app.test_client()
    login_as(client, profile.user_id)

    response = client.get(
        f"/borrower/offerings/{offering.id}"
    )

    assert response.status_code == 404




def test_offering_details_rejects_unapproved_lenders(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    lender = session.get(Lender, loan.lender_id)

    offering = LoanOffering(
        lender_id=lender.id,
        name="Restricted Loan",
        description="Restricted loan offering.",
        minimum_amount=Decimal("1000.00"),
        maximum_amount=Decimal("10000.00"),
        monthly_interest_rate=Decimal("2.0000"),
        minimum_term_months=3,
        maximum_term_months=6,
        is_active=True,
    )

    session.add(offering)
    session.commit()

    client = app.test_client()
    login_as(client, profile.user_id)

    for status in ("pending", "rejected"):
        lender.status = status
        session.commit()

        response = client.get(
            f"/borrower/offerings/{offering.id}"
        )

        assert response.status_code == 404



def test_offering_details_rejects_invalid_ids(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    client = app.test_client()
    login_as(client, profile.user_id)

    for offering_id in (
        "abc",
        "0",
        "-1",
        "1.5",
        "2147483647",
        "2147483648",
    ):
        response = client.get(
            f"/borrower/offerings/{offering_id}"
        )

        assert response.status_code == 404



def test_offering_details_navigation_links(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    profile = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    offering = LoanOffering(
        lender_id=loan.lender_id,
        name="Personal Loan",
        description="Loan for personal needs.",
        minimum_amount=Decimal("5000.00"),
        maximum_amount=Decimal("50000.00"),
        monthly_interest_rate=Decimal("2.0000"),
        minimum_term_months=3,
        maximum_term_months=12,
        is_active=True,
    )

    session.add(offering)
    session.commit()

    client = app.test_client()
    login_as(client, profile.user_id)

    response = client.get("/borrower/offerings")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "View Details" in html
    assert (
        f'href="/borrower/offerings/{offering.id}"'
        in html
    )

    response = client.get(
        f"/borrower/offerings/{offering.id}"
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Back to Loan Offerings" in html
    assert 'href="/borrower/offerings"' in html



@pytest.fixture
def active_offering(session, active_loan):
    loan = session.get(
        Loan,
        active_loan["loan_id"],
    )

    offering = LoanOffering(
        lender_id=loan.lender_id,
        name="Test Personal Loan",
        description="Test loan offering.",
        minimum_amount=Decimal("1000.00"),
        maximum_amount=Decimal("50000.00"),
        monthly_interest_rate=Decimal("2.0000"),
        minimum_term_months=3,
        maximum_term_months=12,
        is_active=True,
    )

    session.add(offering)
    session.commit()

    return offering.id



def get_application_tokens(client, url):
    from html.parser import HTMLParser

    class TokenParser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.tokens = {}

        def handle_starttag(self, tag, attrs):
            if tag == "input":
                attrs = dict(attrs)
                name = attrs.get("name")

                if name in ("csrf_token", "preview_token"):
                    self.tokens[name] = attrs.get("value", "")

    response = client.get(url)
    assert response.status_code == 200

    parser = TokenParser()
    parser.feed(response.get_data(as_text=True))

    return parser.tokens


def create_application_preview(client, offering_id):
    url = f"/borrower/offerings/{offering_id}"

    tokens = get_application_tokens(client, url)

    response = client.post(
        url,
        data={
            "csrf_token": tokens["csrf_token"],
            "requested_amount": "10000.00",
            "term_months": "6",
        },
    )

    return response


def test_borrower_application_preview(
    app, session, active_offering, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    before = session.query(Loan).count()

    response = create_application_preview(
        client, active_offering
    )

    assert response.status_code == 200
    assert b"Loan Repayment Preview" in response.data
    assert b"11,200.00" in response.data
    assert b"1,200.00" in response.data
    assert b"Confirm and Submit Application" in response.data
    assert session.query(Loan).count() == before


def test_borrower_application_confirmation(
    app, session, active_offering, active_loan
):
    import re
    from html import unescape

    loan = session.get(Loan, active_loan["loan_id"])
    borrower_id = loan.borrower_profile_id

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    response = create_application_preview(
        client, active_offering
    )

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    preview_token = re.search(
        r'name="preview_token"\s+value="([^"]+)"',
        html,
    )

    csrf_token = re.search(
        r'name="csrf_token"\s+value="([^"]+)"',
        html,
    )

    assert preview_token is not None
    assert csrf_token is not None

    response = client.post(
        f"/borrower/offerings/{active_offering}/confirm",
        data={
            "preview_token": unescape(preview_token.group(1)),
            "csrf_token": unescape(csrf_token.group(1)),
        },
    )

    assert response.status_code == 302

    application = session.query(Loan).filter_by(
        loan_offering_id=active_offering
    ).one()

    assert application.borrower_profile_id == borrower_id
    assert application.status == "pending"
    assert application.principal == Decimal("10000.00")
    assert application.monthly_interest_rate == Decimal("2.0000")
    assert application.term_months == 6
    assert not application.installments


@pytest.mark.parametrize(
    "amount, term",
    [
        ("500.00", "6"),
        ("60000.00", "6"),
        ("10000.00", "2"),
        ("10000.00", "13"),
        ("10000.00", "121"),
        ("-100.00", "6"),
        ("NaN", "6"),
    ],
)
def test_borrower_invalid_application(
    app, session, active_offering, active_loan,
    amount, term
):
    loan = session.get(Loan, active_loan["loan_id"])
    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    url = f"/borrower/offerings/{active_offering}"
    tokens = get_application_tokens(client, url)

    before = session.query(Loan).count()

    response = client.post(
        url,
        data={
            "csrf_token": tokens["csrf_token"],
            "requested_amount": amount,
            "term_months": term,
        },
    )

    assert response.status_code == 200
    assert b'name="preview_token"' not in response.data
    assert session.query(Loan).count() == before


def test_borrower_confirmation_requires_csrf(
    app, session, active_offering, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    before = session.query(Loan).count()

    response = client.post(
        f"/borrower/offerings/{active_offering}/confirm",
        data={"preview_token": "invalid-token"},
    )

    assert response.status_code == 400
    assert session.query(Loan).count() == before



# MY APPLICATIONS TESTS

def test_my_applications_requires_login(app):
    client = app.test_client()

    response = client.get("/borrower/applications")

    assert response.status_code == 302


def test_my_applications_denies_owner(app, active_loan):
    client = app.test_client()

    login_as(client, active_loan["owner_user_id"])

    response = client.get("/borrower/applications")

    assert response.status_code == 403


@pytest.mark.parametrize(
    "status",
    ["pending", "approved", "rejected", "active", "completed"],
)
def test_my_applications_displays_status(
    app, session, active_loan, status
):
    loan = session.get(Loan, active_loan["loan_id"])

    loan.status = status

    if status == "rejected":
        loan.rejection_reason = "Incomplete requirements."

    session.commit()

    client = app.test_client()

    login_as(client, loan.borrower.user_id)

    response = client.get("/borrower/applications")

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "My Applications" in html
    assert status.title() in html
    assert loan.lender.name in html
    assert "3,000.00" in html

    if status == "rejected":
        assert "Incomplete requirements." in html


def test_my_applications_empty_state(
    app, session
):
    user = User(
        email="emptyapplications@example.com",
        role=User.ROLE_BORROWER,
        is_active=True,
    )

    user.set_password("test-password")

    session.add(user)
    session.flush()

    profile = BorrowerProfile(
        user_id=user.id,
        first_name="Empty",
        last_name="Borrower",
    )

    session.add(profile)
    session.commit()

    client = app.test_client()

    login_as(client, user.id)

    response = client.get("/borrower/applications")

    assert response.status_code == 200
    assert "No Loan Applications Yet" in response.get_data(
        as_text=True
    )


def test_my_applications_data_isolation(
    app, session, active_loan
):
    existing_loan = session.get(
        Loan, active_loan["loan_id"]
    )

    user = User(
        email="privateapplications@example.com",
        role=User.ROLE_BORROWER,
        is_active=True,
    )

    user.set_password("test-password")

    session.add(user)
    session.flush()

    profile = BorrowerProfile(
        user_id=user.id,
        first_name="Private",
        last_name="Borrower",
    )

    session.add(profile)
    session.flush()

    other_loan = Loan(
        borrower_profile_id=profile.id,
        lender_id=existing_loan.lender_id,
        principal=Decimal("98765.43"),
        monthly_interest_rate=Decimal("2.0000"),
        term_months=6,
        status="pending",
    )

    session.add(other_loan)
    session.commit()

    client = app.test_client()

    login_as(client, existing_loan.borrower.user_id)

    response = client.get("/borrower/applications")

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "3,000.00" in html
    assert "98,765.43" not in html


def test_dashboard_has_my_applications_link(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    client = app.test_client()

    login_as(client, loan.borrower.user_id)

    response = client.get("/borrower/")

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "/borrower/applications" in html
    assert "My Applications" in html



# BORROWER LOAN DETAILS TESTS

def test_loan_details_requires_login(app, active_loan):
    client = app.test_client()

    response = client.get(
        f"/borrower/loans/{active_loan['loan_id']}"
    )

    assert response.status_code == 302


def test_loan_details_denies_owner(app, active_loan):
    client = app.test_client()

    login_as(client, active_loan["owner_user_id"])

    response = client.get(
        f"/borrower/loans/{active_loan['loan_id']}"
    )

    assert response.status_code == 403


def test_loan_details_repayment_schedule(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    response = client.get(f"/borrower/loans/{loan.id}")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Loan Information" in html
    assert "Repayment Schedule" in html
    assert "Outstanding Balance" in html
    assert "Payment History" in html
    assert "3,000.00" in html

    for item in loan.installments:
        assert item.due_date.strftime("%b %d, %Y") in html


def test_loan_details_partial_payment(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    loan.installments[0].amount_paid = Decimal("250.00")
    session.commit()

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    response = client.get(f"/borrower/loans/{loan.id}")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "2,750.00" in html
    assert "250.00" in html
    assert "750.00" in html


def test_loan_details_pending(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    loan.status = "pending"
    session.commit()

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    response = client.get(f"/borrower/loans/{loan.id}")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "awaiting lender review" in html
    assert "Repayment Summary" not in html
    assert "Payment History" not in html


def test_loan_details_rejected(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    loan.status = "rejected"
    loan.rejection_reason = "Incomplete documents."
    session.commit()

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    response = client.get(f"/borrower/loans/{loan.id}")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Incomplete documents." in html
    assert "Repayment Summary" not in html
    assert "Payment History" not in html


def test_loan_details_approved(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    loan.status = "approved"
    session.commit()

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    response = client.get(f"/borrower/loans/{loan.id}")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "awaiting loan disbursement" in " ".join(html.split())
    assert "Repayment Schedule" in html
    assert "Payment History" not in html


def test_loan_details_completed(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    for item in loan.installments:
        item.amount_paid = item.amount_due
        item.status = "paid"

    loan.status = "completed"
    session.commit()

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    response = client.get(f"/borrower/loans/{loan.id}")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "fully repaid" in html
    assert "Outstanding Balance" in html
    assert "0.00" in html


def test_loan_details_data_isolation(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    user = User(
        email="otherloandetails@example.com",
        role=User.ROLE_BORROWER,
        is_active=True,
    )

    user.set_password("test-password")

    session.add(user)
    session.flush()

    profile = BorrowerProfile(
        user_id=user.id,
        first_name="Other",
        last_name="Borrower",
    )

    session.add(profile)
    session.commit()

    client = app.test_client()
    login_as(client, user.id)

    response = client.get(f"/borrower/loans/{loan.id}")

    assert response.status_code == 404


def test_loan_details_invalid_id(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    response = client.get("/borrower/loans/2147483648")

    assert response.status_code == 404


def test_applications_has_loan_details_link(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    response = client.get("/borrower/applications")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert f"/borrower/loans/{loan.id}" in html
    assert "View Loan Details" in html


def test_loan_details_payment_history(
    app, session, active_loan
):
    from datetime import date
    from app.models.payment import Payment

    loan = session.get(Loan, active_loan["loan_id"])

    payment = Payment(
        loan_id=loan.id,
        amount=Decimal("250.00"),
        payment_date=date(2026, 1, 15),
        reference_number="TEST-PAYMENT-001",
        recorded_by_user_id=active_loan["owner_user_id"],
    )

    loan.installments[0].amount_paid = Decimal("250.00")

    session.add(payment)
    session.commit()

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    response = client.get(f"/borrower/loans/{loan.id}")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "TEST-PAYMENT-001" in html
    assert "Recorded" in html
    assert "2,750.00" in html


def test_loan_details_reversed_payment(
    app, session, active_loan
):
    from datetime import date
    from app.models.payment import Payment
    from app.models.payment_reversal import PaymentReversal

    loan = session.get(Loan, active_loan["loan_id"])

    payment = Payment(
        loan_id=loan.id,
        amount=Decimal("250.00"),
        payment_date=date(2026, 1, 15),
        reference_number="TEST-REVERSED-001",
        recorded_by_user_id=active_loan["owner_user_id"],
    )

    session.add(payment)
    session.flush()

    reversal = PaymentReversal(
        payment_id=payment.id,
        reason="Test payment reversal",
        reversed_by_user_id=active_loan["owner_user_id"],
    )

    session.add(reversal)
    session.commit()

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    captured = {}

    def record_template(sender, template, context, **extra):
        captured.update(context)

    with template_rendered.connected_to(record_template, app):
        response = client.get(f"/borrower/loans/{loan.id}")

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "TEST-REVERSED-001" in html
    assert "Reversed" in html
    assert captured["total_paid"] == Decimal("0.00")
    assert captured["outstanding_balance"] == Decimal("3000.00")



# FINAL BORROWER APPLICATION SECURITY TESTS

def security_preview_tokens(client, offering_id):
    from html.parser import HTMLParser

    class TokenParser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.tokens = {}

        def handle_starttag(self, tag, attrs):
            if tag == "input":
                attrs = dict(attrs)
                name = attrs.get("name")

                if name in ("csrf_token", "preview_token"):
                    self.tokens[name] = attrs.get("value", "")

    response = create_application_preview(client, offering_id)

    assert response.status_code == 200

    parser = TokenParser()
    parser.feed(response.get_data(as_text=True))

    assert "preview_token" in parser.tokens
    assert "csrf_token" in parser.tokens

    return parser.tokens


def test_security_rejects_tampered_preview(
    app, session, active_loan, active_offering
):
    loan = session.get(Loan, active_loan["loan_id"])
    client = app.test_client()

    login_as(client, loan.borrower.user_id)

    tokens = security_preview_tokens(client, active_offering)

    before = session.query(Loan).count()

    tokens["preview_token"] += "tampered"

    response = client.post(
        f"/borrower/offerings/{active_offering}/confirm",
        data=tokens,
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert "invalid or expired" in response.get_data(as_text=True)
    assert session.query(Loan).count() == before


def test_security_rejects_expired_preview(
    app, session, active_loan, active_offering, monkeypatch
):
    from itsdangerous import TimestampSigner

    loan = session.get(Loan, active_loan["loan_id"])
    client = app.test_client()

    login_as(client, loan.borrower.user_id)

    tokens = security_preview_tokens(client, active_offering)

    before = session.query(Loan).count()

    original_timestamp = TimestampSigner.get_timestamp
    future_timestamp = original_timestamp(
        TimestampSigner("test-key")
    ) + 901

    with monkeypatch.context() as patch:
        patch.setattr(
            TimestampSigner,
            "get_timestamp",
            lambda self: future_timestamp,
        )

        response = client.post(
            f"/borrower/offerings/{active_offering}/confirm",
            data=tokens,
        )

    assert response.status_code == 302
    assert session.query(Loan).count() == before


def test_security_rejects_changed_offering_terms(
    app, session, active_loan, active_offering
):
    loan = session.get(Loan, active_loan["loan_id"])
    client = app.test_client()

    login_as(client, loan.borrower.user_id)

    tokens = security_preview_tokens(client, active_offering)

    before = session.query(Loan).count()

    offering = session.get(LoanOffering, active_offering)
    offering.monthly_interest_rate = Decimal("3.0000")
    session.commit()

    response = client.post(
        f"/borrower/offerings/{active_offering}/confirm",
        data=tokens,
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert "terms have changed" in response.get_data(as_text=True)
    assert session.query(Loan).count() == before


def test_security_rejects_repeated_confirmation(
    app, session, active_loan, active_offering
):
    loan = session.get(Loan, active_loan["loan_id"])
    client = app.test_client()

    login_as(client, loan.borrower.user_id)

    tokens = security_preview_tokens(client, active_offering)

    before = session.query(Loan).count()

    url = f"/borrower/offerings/{active_offering}/confirm"

    first_response = client.post(url, data=tokens)

    assert first_response.status_code == 302
    assert session.query(Loan).count() == before + 1

    second_response = client.post(
        url,
        data=tokens,
        follow_redirects=True,
    )

    assert second_response.status_code == 200
    assert "generate a new repayment preview" in (
        second_response.get_data(as_text=True)
    )
    assert session.query(Loan).count() == before + 1


def test_security_rejects_wrong_offering_id(
    app, session, active_loan, active_offering
):
    loan = session.get(Loan, active_loan["loan_id"])
    client = app.test_client()

    login_as(client, loan.borrower.user_id)

    tokens = security_preview_tokens(client, active_offering)

    before = session.query(Loan).count()

    response = client.post(
        f"/borrower/offerings/{active_offering + 1}/confirm",
        data=tokens,
    )

    assert response.status_code == 403
    assert session.query(Loan).count() == before


def test_security_rejects_deactivated_offering(
    app, session, active_loan, active_offering
):
    loan = session.get(Loan, active_loan["loan_id"])
    client = app.test_client()

    login_as(client, loan.borrower.user_id)

    tokens = security_preview_tokens(client, active_offering)

    before = session.query(Loan).count()

    offering = session.get(LoanOffering, active_offering)
    offering.is_active = False
    session.commit()

    response = client.post(
        f"/borrower/offerings/{active_offering}/confirm",
        data=tokens,
    )

    assert response.status_code == 302
    assert session.query(Loan).count() == before

# DATABASE-LEVEL APPLICATION IDEMPOTENCY TESTS

def test_security_rejects_confirmation_with_replayed_session(
    app, session, active_loan, active_offering
):
    from hashlib import sha256

    loan = session.get(Loan, active_loan["loan_id"])
    borrower_id = loan.borrower_profile_id

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    tokens = security_preview_tokens(
        client, active_offering
    )

    # Preserve the session before confirmation.
    with client.session_transaction() as flask_session:
        original_session = dict(flask_session)

    nonce = original_session["borrower_preview_nonce"]

    expected_key = sha256(
        f"{borrower_id}:{nonce}".encode("utf-8")
    ).hexdigest()

    before = session.query(Loan).count()

    url = f"/borrower/offerings/{active_offering}/confirm"

    first_response = client.post(
        url,
        data=tokens,
        follow_redirects=True,
    )

    assert first_response.status_code == 200

    assert "successfully and is pending review" in (
        first_response.get_data(as_text=True)
    )

    assert session.query(Loan).count() == before + 1

    application = session.query(Loan).filter_by(
        application_submission_key=expected_key
    ).one()

    assert application.borrower_profile_id == borrower_id
    assert application.status == "pending"

    # Confirm that the original session nonce was removed.
    with client.session_transaction() as flask_session:
        assert "borrower_preview_nonce" not in flask_session

    # Simulate replaying a previously valid session.
    with client.session_transaction() as flask_session:
        flask_session.clear()
        flask_session.update(original_session)

    second_response = client.post(
        url,
        data=tokens,
        follow_redirects=True,
    )

    assert second_response.status_code == 200

    assert "already been submitted" in (
        second_response.get_data(as_text=True)
    )

    assert session.query(Loan).count() == before + 1

    assert session.query(Loan).filter_by(
        application_submission_key=expected_key
    ).count() == 1


def test_security_allows_new_confirmation_with_same_terms(
    app, session, active_loan, active_offering
):
    loan = session.get(Loan, active_loan["loan_id"])

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    before = session.query(Loan).count()

    url = f"/borrower/offerings/{active_offering}/confirm"

    first_tokens = security_preview_tokens(
        client, active_offering
    )

    first_response = client.post(
        url,
        data=first_tokens,
        follow_redirects=True,
    )

    assert first_response.status_code == 200

    assert "successfully and is pending review" in (
        first_response.get_data(as_text=True)
    )

    assert session.query(Loan).count() == before + 1

    # Generate a new preview with identical loan terms.
    second_tokens = security_preview_tokens(
        client, active_offering
    )

    assert (
        first_tokens["preview_token"]
        != second_tokens["preview_token"]
    )

    second_response = client.post(
        url,
        data=second_tokens,
        follow_redirects=True,
    )

    assert second_response.status_code == 200

    assert "successfully and is pending review" in (
        second_response.get_data(as_text=True)
    )

    assert session.query(Loan).count() == before + 2

    applications = session.query(Loan).filter_by(
        loan_offering_id=active_offering
    ).all()

    assert len(applications) == 2

    first, second = applications

    assert first.id != second.id
    assert first.principal == second.principal
    assert first.term_months == second.term_months

    assert first.application_submission_key is not None
    assert second.application_submission_key is not None

    assert (
        first.application_submission_key
        != second.application_submission_key
    )


# BORROWER PORTAL FINALIZATION TESTS

def test_finalization_submission_date_ph_time(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    loan.created_at = datetime(
        2026, 12, 7, 18, 30, 0,
        tzinfo=timezone.utc,
    )
    session.commit()

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    response = client.get("/borrower/applications")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Date Submitted" in html
    assert "Dec 08, 2026 02:30:00 AM (PHT)" in html


@pytest.mark.parametrize(
    "amount, term, message, invalid_field",
    [
        (
            "", "6",
            "Please enter your requested loan amount.",
            "requested_amount",
        ),
        (
            "10000.00", "",
            "Please enter your repayment term in months.",
            "term_months",
        ),
    ],
)
def test_finalization_required_field_feedback(
    app, session, active_loan, active_offering,
    amount, term, message, invalid_field,
):
    from html.parser import HTMLParser

    class FieldParser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.invalid_fields = set()

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)

            if (
                tag == "input"
                and "is-invalid" in attrs.get("class", "").split()
            ):
                self.invalid_fields.add(attrs.get("name"))

    loan = session.get(Loan, active_loan["loan_id"])
    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    url = f"/borrower/offerings/{active_offering}"
    tokens = get_application_tokens(client, url)

    before = session.query(Loan).count()

    response = client.post(
        url,
        data={
            "csrf_token": tokens["csrf_token"],
            "requested_amount": amount,
            "term_months": term,
        },
    )

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert message in html
    assert 'name="preview_token"' not in html
    assert session.query(Loan).count() == before

    parser = FieldParser()
    parser.feed(html)

    assert parser.invalid_fields == {invalid_field}


@pytest.mark.parametrize(
    "days_offset, expected_status",
    [
        (-1, "overdue"),
        (0, "pending"),
        (1, "upcoming"),
    ],
)
def test_finalization_next_unpaid_installment(
    app, session, active_loan, monkeypatch,
    days_offset, expected_status,
):
    from datetime import date

    today = date(2026, 12, 7)

    monkeypatch.setattr(
        "app.borrower.routes.ph_today",
        lambda: today,
    )

    loan = session.get(Loan, active_loan["loan_id"])
    first, second, third = loan.installments

    first.due_date = today - timedelta(days=30)
    first.amount_paid = first.amount_due
    first.status = "paid"

    second.due_date = today + timedelta(days=days_offset)
    second.amount_paid = Decimal("250.00")
    second.status = "upcoming"

    third.due_date = today + timedelta(days=30)
    third.amount_paid = Decimal("0.00")
    third.status = "upcoming"

    session.commit()

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    captured = {}

    def record_template(sender, template, context, **extra):
        captured.update(context)

    with template_rendered.connected_to(record_template, app):
        response = client.get(f"/borrower/loans/{loan.id}")

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Next Unpaid Installment" in html
    assert captured["next_installment"].id == second.id

    assert (
        captured["next_installment"].outstanding_balance
        == Decimal("750.00")
    )

    assert (
        captured["installment_statuses"][second.id]
        == expected_status
    )

    assert captured["total_paid"] == Decimal("1250.00")
    assert captured["outstanding_balance"] == Decimal("1750.00")

    if expected_status == "overdue":
        assert captured["overdue_count"] == 1
        assert "Overdue Installment Warning" in html
        assert "No automatic late fees are applied." in html
    else:
        assert captured["overdue_count"] == 0
        assert "Overdue Installment Warning" not in html

    session.refresh(second)
    assert second.status == "upcoming"


def test_finalization_overdue_warning_is_loan_specific(
    app, session, active_loan, monkeypatch
):
    from datetime import date

    today = date(2026, 12, 7)

    monkeypatch.setattr(
        "app.borrower.routes.ph_today",
        lambda: today,
    )

    loan = session.get(Loan, active_loan["loan_id"])

    for number, item in enumerate(
        loan.installments, start=1
    ):
        item.due_date = today + timedelta(days=30 * number)
        item.status = "upcoming"

    other_loan = Loan(
        borrower_profile_id=loan.borrower_profile_id,
        lender_id=loan.lender_id,
        principal=Decimal("1000.00"),
        monthly_interest_rate=Decimal("0"),
        term_months=1,
        status="active",
    )

    session.add(other_loan)
    session.flush()

    session.add(
        Installment(
            loan_id=other_loan.id,
            installment_number=1,
            due_date=today - timedelta(days=1),
            amount_due=Decimal("1000.00"),
            amount_paid=Decimal("0.00"),
            status="upcoming",
        )
    )

    session.commit()

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    response = client.get(f"/borrower/loans/{loan.id}")

    assert response.status_code == 200
    assert b"Overdue Installment Warning" not in response.data

    response = client.get(
        f"/borrower/loans/{other_loan.id}"
    )

    assert response.status_code == 200
    assert b"Overdue Installment Warning" in response.data


@pytest.mark.parametrize(
    "status",
    ["pending", "approved", "rejected", "completed"],
)
def test_finalization_inactive_loan_has_no_next_due_warning(
    app, session, active_loan, status
):
    loan = session.get(Loan, active_loan["loan_id"])
    loan.status = status

    if status == "completed":
        for item in loan.installments:
            item.amount_paid = item.amount_due
            item.status = "paid"

    session.commit()

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    response = client.get(f"/borrower/loans/{loan.id}")

    assert response.status_code == 200
    assert b"Next Unpaid Installment" not in response.data
    assert b"Overdue Installment Warning" not in response.data

    if status == "approved":
        assert b"not yet active until disbursement" in response.data


def test_finalization_reversed_and_recorded_payment_balances(
    app, session, active_loan
):
    from datetime import date
    from app.models.payment import Payment
    from app.models.payment_reversal import PaymentReversal

    loan = session.get(Loan, active_loan["loan_id"])
    owner_id = active_loan["owner_user_id"]

    recorded = Payment(
        loan_id=loan.id,
        amount=Decimal("250.00"),
        payment_date=date(2026, 1, 15),
        reference_number="FINALIZATION-RECORDED",
        recorded_by_user_id=owner_id,
    )

    reversed_payment = Payment(
        loan_id=loan.id,
        amount=Decimal("400.00"),
        payment_date=date(2026, 1, 16),
        reference_number="FINALIZATION-REVERSED",
        recorded_by_user_id=owner_id,
    )

    session.add_all([recorded, reversed_payment])
    session.flush()

    session.add(
        PaymentReversal(
            payment_id=reversed_payment.id,
            reason="Test reversal",
            reversed_by_user_id=owner_id,
        )
    )

    loan.installments[0].amount_paid = Decimal("250.00")

    session.commit()

    client = app.test_client()
    login_as(client, loan.borrower.user_id)

    captured = {}

    def record_template(sender, template, context, **extra):
        captured.update(context)

    with template_rendered.connected_to(record_template, app):
        response = client.get(f"/borrower/loans/{loan.id}")

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "FINALIZATION-RECORDED" in html
    assert "FINALIZATION-REVERSED" in html
    assert "Recorded" in html
    assert "Reversed" in html

    assert captured["total_repayment"] == Decimal("3000.00")
    assert captured["total_paid"] == Decimal("250.00")
    assert captured["outstanding_balance"] == Decimal("2750.00")

    assert (
        captured["next_installment"].outstanding_balance
        == Decimal("750.00")
    )


def test_finalization_other_borrower_cannot_view_repayment_data(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    other_user = User(
        email="finalization-other@example.com",
        role=User.ROLE_BORROWER,
        is_active=True,
    )

    other_user.set_password("test-password")
    session.add(other_user)
    session.flush()

    session.add(
        BorrowerProfile(
            user_id=other_user.id,
            first_name="Other",
            last_name="Borrower",
        )
    )

    session.commit()

    client = app.test_client()
    login_as(client, other_user.id)

    response = client.get(f"/borrower/loans/{loan.id}")

    assert response.status_code == 404
    assert b"Next Unpaid Installment" not in response.data
    assert b"Outstanding Balance" not in response.data
    assert b"Payment History" not in response.data
