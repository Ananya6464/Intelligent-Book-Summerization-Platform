import os
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager

from extensions import db, login_manager

def create_app():
    app = Flask(__name__)
    
    # Configuration
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev_secret_key_123')
    
    # Use SQLite for simplicity during development
    basedir = os.path.abspath(os.path.dirname(__file__))
    app.config['SQLALCHEMY_DATABASE_URI'] = f"sqlite:///{os.path.join(basedir, 'summarization.db')}"
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    
    # Upload folder configuration
    app.config['UPLOAD_FOLDER'] = os.path.join(basedir, 'uploads')
    
    # Ensure upload folder exists
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    # Init extensions
    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'login' # Route for unauthenticated users
    login_manager.login_message_category = 'info'

    # Important: import models after initializing db to avoid circular imports
    with app.app_context():
        import models
        
        @login_manager.user_loader
        def load_user(user_id):
            return models.User.query.get(int(user_id))
            
        import routes_auth
        import routes_core
        import routes_admin
        routes_auth.register_auth_routes(app)
        routes_core.register_core_routes(app)
        routes_admin.register_admin_routes(app)
        
        db.create_all()

    return app

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True)
