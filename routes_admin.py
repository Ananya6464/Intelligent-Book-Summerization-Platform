from flask import render_template, request, redirect, url_for, flash, jsonify, send_file
from flask_login import login_required, current_user
from functools import wraps
from models import User, Role, RolePermission, UserHistory, Book, Summary, ContentStatus, ActivityLog, SystemSetting, Notification
from extensions import db
from sqlalchemy import func
import psutil
import os
import json
from datetime import datetime, timedelta, timezone

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            flash('You do not have permission to access that page.', 'danger')
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated_function

def log_activity(admin_id, action_type, target_id=None, details=None):
    log = ActivityLog(admin_id=admin_id, action_type=action_type, target_id=target_id, details=json.dumps(details) if details else None)
    db.session.add(log)
    db.session.commit()

def register_admin_routes(app):
    @app.route('/admin')
    @app.route('/admin/dashboard')
    @login_required
    @admin_required
    def admin_dashboard():
        # Analytics Stats
        total_users = User.query.count()
        total_books = Book.query.count()
        total_summaries = Summary.query.count()
        
        # Trends (last 7 days counts)
        week_ago = datetime.now(timezone.utc) - timedelta(days=7)
        new_books_count = Book.query.filter(Book.upload_date >= week_ago).count()
        active_users_count = db.session.query(func.count(func.distinct(UserHistory.user_id)))\
                                     .filter(UserHistory.login_time >= week_ago).scalar()

        users = User.query.all()
        user_stats = []
        for user in users:
            login_count = UserHistory.query.filter_by(user_id=user.user_id).count()
            last_login = UserHistory.query.filter_by(user_id=user.user_id)\
                                    .order_by(UserHistory.login_time.desc()).first()
            doc_count = Book.query.filter_by(uploaded_by=user.user_id).count()
            
            user_stats.append({
                'user': user,
                'login_count': login_count,
                'last_login': last_login.login_time if last_login else None,
                'doc_count': doc_count
            })
            
        return render_template('admin/dashboard.html', 
                             stats=user_stats, 
                             total_users=total_users, 
                             total_books=total_books,
                             total_summaries=total_summaries,
                             new_books_count=new_books_count,
                             active_users_count=active_users_count)

    # User Control
    @app.route('/admin/user/<int:user_id>/suspend', methods=['POST'])
    @login_required
    @admin_required
    def toggle_suspend(user_id):
        if user_id == int(current_user.get_id()):
            flash("You cannot suspend yourself.", "danger")
            return redirect(url_for('admin_dashboard'))
        
        user = User.query.get_or_404(user_id)
        user.is_suspended = not user.is_suspended
        action = "Suspended" if user.is_suspended else "Reactivated"
        log_activity(current_user.user_id, f"{action} User", target_id=user_id, details={'email': user.email})
        db.session.commit()
        flash(f"User {user.email} {action.lower()}.", "success")
        return redirect(url_for('admin_dashboard'))

    @app.route('/admin/user/<int:user_id>/toggle_role', methods=['POST'])
    @login_required
    @admin_required
    def toggle_role(user_id):
        if user_id == int(current_user.get_id()):
            flash("You cannot change your own role.", "danger")
            return redirect(url_for('admin_dashboard'))
        
        user = User.query.get_or_404(user_id)
        admin_role = Role.query.filter_by(name='Admin').first()
        user_role = Role.query.filter_by(name='User').first()
        
        if not admin_role or not user_role:
            flash("System roles not initialized. Run seed_db.py", "danger")
            return redirect(url_for('admin_dashboard'))

        if user.role_id == admin_role.role_id:
            user.role_id = user_role.role_id
            new_role = "User"
        else:
            user.role_id = admin_role.role_id
            new_role = "Admin"
            
        db.session.commit()
        log_activity(current_user.user_id, f"Changed Role to {new_role}", target_id=user_id)
        flash(f"User {user.email} is now a {new_role}.", "success")
        return redirect(url_for('admin_dashboard'))

    @app.route('/admin/user/<int:user_id>/history')
    @login_required
    @admin_required
    def user_history(user_id):
        user = User.query.get_or_404(user_id)
        history = UserHistory.query.filter_by(user_id=user_id).order_by(UserHistory.login_time.desc()).all()
        return render_template('admin/user_history.html', user=user, history=history)

    # Moderation
    @app.route('/admin/moderation/books')
    @login_required
    @admin_required
    def moderate_books():
        pending_books = Book.query.filter_by(status=ContentStatus.PENDING).all()
        return render_template('admin/moderate_books.html', books=pending_books)

    @app.route('/admin/book/<int:book_id>/approve', methods=['POST'])
    @login_required
    @admin_required
    def approve_book(book_id):
        book = Book.query.get_or_404(book_id)
        status_str = request.form.get('status') # 'APPROVED' or 'REJECTED'
        book.status = ContentStatus[status_str]
        log_activity(current_user.user_id, f"Moderate Book: {status_str}", target_id=book_id)
        db.session.commit()
        flash(f"Book '{book.title}' {status_str.lower()}.", "success")
        return redirect(url_for('moderate_books'))

    # System Monitoring
    @app.route('/admin/system')
    @login_required
    @admin_required
    def system_monitoring():
        health = {
            'cpu_usage': psutil.cpu_percent(),
            'memory_usage': psutil.virtual_memory().percent,
            'disk_usage': psutil.disk_usage('/').percent,
            'boot_time': datetime.fromtimestamp(psutil.boot_time()).strftime("%Y-%m-%d %H:%M:%S")
        }
        return render_template('admin/system.html', health=health)

    # Activity Logs
    @app.route('/admin/logs')
    @login_required
    @admin_required
    def view_logs():
        logs = ActivityLog.query.order_by(ActivityLog.timestamp.desc()).limit(100).all()
        return render_template('admin/logs.html', logs=logs)

    # Notifications
    @app.route('/admin/notify', methods=['GET', 'POST'])
    @login_required
    @admin_required
    def send_notification():
        if request.method == 'POST':
            message = request.form.get('message')
            user_id = request.form.get('user_id') # empty for global
            new_notif = Notification(message=message, user_id=int(user_id) if user_id else None)
            db.session.add(new_notif)
            db.session.commit()
            flash("Notification sent!", "success")
            return redirect(url_for('admin_dashboard'))
        
        users = User.query.all()
        return render_template('admin/notify.html', users=users)

    # Export
    @app.route('/admin/export')
    @login_required
    @admin_required
    def export_data():
        data = {
            'users': [u.email for u in User.query.all()],
            'books_count': Book.query.count()
        }
        # In a real app, you'd dump the whole DB or selected tables to JSON/CSV
        export_file = os.path.join(app.config['UPLOAD_FOLDER'], 'export.json')
        with open(export_file, 'w') as f:
            json.dump(data, f)
        return send_file(export_file, as_attachment=True)

    # Settings
    @app.route('/admin/settings', methods=['GET', 'POST'])
    @login_required
    @admin_required
    def admin_settings():
        if request.method == 'POST':
            # Handle multiple settings update
            for key, value in request.form.items():
                setting = SystemSetting.query.filter_by(key=key).first()
                if not setting:
                    setting = SystemSetting(key=key, value=value)
                    db.session.add(setting)
                else:
                    setting.value = value
            db.session.commit()
            log_activity(current_user.user_id, "Updated System Settings")
            flash("Settings updated successfully!", "success")
            return redirect(url_for('admin_settings'))
        
        settings = SystemSetting.query.all()
        return render_template('admin/settings.html', settings=settings)

