from app import create_app
from extensions import db
from models import Role, User

def seed():
    app = create_app()
    with app.app_context():
        # Create all tables
        db.create_all()
        
        # Check and create roles
        admin_role = Role.query.filter_by(name='Admin').first()
        if not admin_role:
            admin_role = Role(name='Admin', description='Full system access')
            db.session.add(admin_role)
            
        user_role = Role.query.filter_by(name='User').first()
        if not user_role:
            user_role = Role(name='User', description='Standard member access')
            db.session.add(user_role)
            
        db.session.commit()
        
        # Create default admin user
        admin_user = User.query.filter_by(email='admin@test.com').first()
        if not admin_user:
            admin_user = User(
                name='Grand Admin',
                email='admin@test.com',
                role=admin_role
            )
            admin_user.set_password('admin')
            db.session.add(admin_user)
            db.session.commit()
            print("Admin user seeded: admin@test.com / admin")
        else:
            print("Admin user already exists.")

if __name__ == '__main__':
    seed()
