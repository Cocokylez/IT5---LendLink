
from flask import Flask, render_template
from app.payments import payments as payments_blueprint
from config import Config
from app.extensions import db, migrate, login_manager, csrf
from app.auth import auth
from app.reports import reports as reports_blueprint
from app.lender import lender as lender_blueprint
from app.borrower import borrower as borrower_blueprint
from app.services.datetime_utils import to_ph_time
import app.models  # noqa: F401


@login_manager.user_loader
def load_user(user_id):
    from app.models import User

    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to access this page."
    login_manager.login_message_category = "info"

    # Register reusable Philippine timestamp formatting.
    @app.template_filter("ph_datetime")
    def format_ph_datetime(value):
        local_time = to_ph_time(value)

        if local_time is None:
            return "N/A"

        return local_time.strftime("%b %d, %Y %I:%M:%S %p") + " (PHT)"

    # Load route decorators before registering the blueprints.
    from app.payments import routes as payments_routes  # noqa: F401
    from app.auth import routes  # noqa: F401
    from app.reports import routes as reports_routes  # noqa: F401
    from app.lender import routes as lender_routes  # noqa: F401
    from app.lender import offering_routes  # noqa: F401
    from app.borrower import routes as borrower_routes  # noqa: F401

    app.register_blueprint(auth)
    app.register_blueprint(reports_blueprint)
    app.register_blueprint(lender_blueprint)
    app.register_blueprint(borrower_blueprint)
    app.register_blueprint(payments_blueprint)

    from app.auth.commands import create_owner

    app.cli.add_command(create_owner)

    @app.route("/")
    def index():
        return render_template("base.html")

    return app
