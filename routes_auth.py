from flask import render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, login_required, current_user
from models import User, UserHistory
from extensions import db

# In a larger app, this would be a Blueprint. We'll keep it simple for now and import into app.py
def register_auth_routes(app):
    @app.route('/register', methods=['GET', 'POST'])
    def register():
        if current_user.is_authenticated:
            return redirect(url_for('dashboard'))

        if request.method == 'POST':
            name = request.form.get('name')
            email = request.form.get('email')
            password = request.form.get('password')

            if User.query.filter_by(email=email).first():
                flash('Email address already exists', 'danger')
                return redirect(url_for('register'))

            from models import Role
            user_role = Role.query.filter_by(name='User').first()

            new_user = User(name=name, email=email, role=user_role)
            new_user.set_password(password)
            
            db.session.add(new_user)
            db.session.commit()

            flash('Registration successful! Please log in.', 'success')
            return redirect(url_for('login'))

        return render_template('register.html')

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if current_user.is_authenticated:
            return redirect(url_for('dashboard'))

        if request.method == 'POST':
            email = request.form.get('email')
            password = request.form.get('password')
            remember = True if request.form.get('remember') else False

            user = User.query.filter_by(email=email).first()

            if not user or not user.check_password(password):
                flash('Please check your login details and try again.', 'danger')
                return redirect(url_for('login'))
            
            if user.is_suspended:
                flash('Your account has been suspended. Please contact the administrator.', 'warning')
                return redirect(url_for('login'))

            login_user(user, remember=remember)
            
            # Log the login event
            ip_addr = request.remote_addr 
            history_entry = UserHistory(user_id=user.user_id, ip_address=ip_addr)
            db.session.add(history_entry)
            db.session.commit()
            
            # Redirect to admin dashboard if admin
            if user.is_admin:
                return redirect(url_for('admin_dashboard'))
                
            return redirect(url_for('dashboard'))

        return render_template('login.html')

    @app.route('/logout')
    @login_required
    def logout():
        logout_user()
        return redirect(url_for('login'))
