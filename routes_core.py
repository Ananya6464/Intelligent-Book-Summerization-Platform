import os
from flask import render_template, request, redirect, url_for, flash, current_app, send_file, jsonify
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from models import Book, RawText, Summary
from extensions import db
from utils import allowed_file, extract_text_from_file, generate_summary, generate_mindmap, generate_flashcards, generate_quiz
import io
from concurrent.futures import ThreadPoolExecutor, as_completed

def register_core_routes(app):
    @app.route('/')
    def index():
        return render_template('index.html')

    @app.route('/dashboard')
    @login_required
    def dashboard():
        books = Book.query.filter_by(uploaded_by=current_user.user_id).order_by(Book.upload_date.desc()).all()
        return render_template('dashboard.html', books=books)

    @app.route('/upload', methods=['GET', 'POST'])
    @login_required
    def upload():
        if request.method == 'POST':
            title = request.form.get('title')
            author = request.form.get('author')
            summary_types = request.form.getlist('summary_types')
            
            # Check if file part is present
            if 'file' not in request.files:
                flash('No file part', 'danger')
                return redirect(request.url)
                
            file = request.files['file']
            
            # If user does not select file, browser also submits an empty part without filename
            if file.filename == '':
                flash('No selected file', 'danger')
                return redirect(request.url)
                
            if file and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                
                # Save temporarily
                file_path = os.path.join(current_app.config['UPLOAD_FOLDER'], filename)
                file.save(file_path)
                
                # 1. Create Book entry
                new_book = Book(title=title, author=author, uploaded_by=current_user.user_id)
                db.session.add(new_book)
                db.session.flush() # Get the book_id
                
                # 2. Extract Text
                extracted_text = extract_text_from_file(file_path)
                
                # Cleanup temporal file
                if os.path.exists(file_path):
                    os.remove(file_path)
                    
                if not extracted_text:
                    db.session.rollback()
                    flash(f'Failed to extract text from {filename}. Please try another file.', 'danger')
                    return redirect(request.url)
                    
                # 3. Create RawText entry
                raw_text_entry = RawText(book_id=new_book.book_id, full_text=extracted_text)
                db.session.add(raw_text_entry)
                
                # 4. Generate & Create Summary entry for each type in parallel
                try:
                    if not summary_types:
                        summary_types = ['short'] # Default

                    def generate_single_summary(s_type, text):
                        if s_type == 'mindmap':
                            return s_type, generate_mindmap(text, title=title)
                        elif s_type == 'flashcards':
                            return s_type, generate_flashcards(text)
                        elif s_type == 'quiz':
                            return s_type, generate_quiz(text, num_questions=5)
                        else:
                            return s_type, generate_summary(text, s_type)
                            
                    with ThreadPoolExecutor() as executor:
                        futures = [executor.submit(generate_single_summary, s, extracted_text) for s in summary_types]
                        for future in as_completed(futures):
                            s_type, s_text = future.result()
                            summary_entry = Summary(book_id=new_book.book_id, 
                                                  summary_text=s_text, 
                                                  summary_type=s_type)
                            db.session.add(summary_entry)
                    
                    db.session.commit()
                    
                    flash(f'Successfully uploaded and processed {title}!', 'success')
                    return redirect(url_for('view_book', book_id=new_book.book_id))
                    
                except Exception as e:
                    db.session.rollback()
                    flash(f'Error processing summaries: {str(e)}', 'danger')
                    return redirect(request.url)
                    
            else:
                flash('Allowed file types are .txt, .pdf, .docx', 'danger')
                return redirect(request.url)

        return render_template('upload.html')

    @app.route('/book/<int:book_id>')
    @login_required
    def view_book(book_id):
        book = Book.query.get_or_404(book_id)
        
        # Security: ensure user owns book
        if book.uploaded_by != current_user.user_id:
            flash("You do not have permission to view this book.", "danger")
            return redirect(url_for('dashboard'))
            
        raw_text = RawText.query.filter_by(book_id=book_id).first()
        summaries = Summary.query.filter_by(book_id=book_id).order_by(Summary.created_at.desc()).all()
        
        return render_template('summary.html', book=book, raw_text=raw_text, summaries=summaries)

    @app.route('/download/<int:summary_id>')
    @login_required
    def download_summary(summary_id):
        summary = Summary.query.get_or_404(summary_id)
        book = Book.query.get(summary.book_id)
        
        if book.uploaded_by != current_user.user_id:
            flash("Permission denied.", "danger")
            return redirect(url_for('dashboard'))
            
        # Create a text file in memory
        file_io = io.BytesIO()
        content = f"Title: {book.title}\nType: {summary.summary_type}\n\n{summary.summary_text}"
        file_io.write(content.encode('utf-8'))
        file_io.seek(0)
        
        filename = f"{secure_filename(book.title)}_{summary.summary_type}.txt"
        
        return send_file(
            file_io,
            as_attachment=True,
            download_name=filename,
            mimetype='text/plain'
        )

    @app.route('/delete/<int:summary_id>', methods=['POST'])
    @login_required
    def delete_summary(summary_id):
        summary = Summary.query.get_or_404(summary_id)
        book = Book.query.get(summary.book_id)
        
        # Verify ownership
        if book.uploaded_by != current_user.user_id:
            flash("Permission denied.", "danger")
            return redirect(url_for('dashboard'))
            
        try:
            db.session.delete(summary)
            db.session.commit()
            flash("Summary deleted successfully.", "success")
        except Exception as e:
            db.session.rollback()
            flash(f"Error deleting summary: {str(e)}", "danger")
            
        return redirect(url_for('view_book', book_id=book.book_id))

    @app.route('/delete_book/<int:book_id>', methods=['POST'])
    @login_required
    def delete_book(book_id):
        book = Book.query.get_or_404(book_id)
        
        # Verify ownership
        if book.uploaded_by != current_user.user_id:
            flash("Permission denied.", "danger")
            return redirect(url_for('dashboard'))
            
        try:
            db.session.delete(book)
            db.session.commit()
            flash("Document deleted successfully.", "success")
        except Exception as e:
            db.session.rollback()
            flash(f"Error deleting document: {str(e)}", "danger")
            
        return redirect(url_for('dashboard'))

    @app.route('/book/<int:book_id>/flashcards', methods=['POST'])
    @login_required
    def regenerate_flashcards_route(book_id):
        book = Book.query.get_or_404(book_id)
        if book.uploaded_by != current_user.user_id:
            flash("Permission denied.", "danger")
            return redirect(url_for('dashboard'))
            
        count = int(request.form.get('flashcard_count', 10))
        raw_text = RawText.query.filter_by(book_id=book_id).first()
        
        if not raw_text:
            flash("Original text not found.", "danger")
            return redirect(url_for('view_book', book_id=book_id))
            
        try:
            # Generate new flashcards
            new_fc_text = generate_flashcards(raw_text.full_text, num_cards=count)
            
            # Find existing flashcards summary or create new
            fc_summary = Summary.query.filter_by(book_id=book_id, summary_type='flashcards').first()
            if fc_summary:
                fc_summary.summary_text = new_fc_text
            else:
                fc_summary = Summary(book_id=book_id, summary_text=new_fc_text, summary_type='flashcards')
                db.session.add(fc_summary)
            
            db.session.commit()
            flash(f"Successfully generated {count} new flashcards.", "success")
        except Exception as e:
            db.session.rollback()
            flash(f"Error regenerating flashcards: {str(e)}", "danger")
            
        return redirect(url_for('view_book', book_id=book_id))


    @app.route('/book/<int:book_id>/quiz', methods=['POST'])
    @login_required
    def regenerate_quiz_route(book_id):
        book = Book.query.get_or_404(book_id)
        if book.uploaded_by != current_user.user_id:
            flash("Permission denied.", "danger")
            return redirect(url_for('dashboard'))
            
        count = int(request.form.get('quiz_count', 5))
        raw_text = RawText.query.filter_by(book_id=book_id).first()
        
        if not raw_text:
            flash("Original text not found.", "danger")
            return redirect(url_for('view_book', book_id=book_id))
            
        try:
            # Generate new quiz
            new_quiz_text = generate_quiz(raw_text.full_text, num_questions=count)
            
            # Find existing quiz summary or create new
            quiz_summary = Summary.query.filter_by(book_id=book_id, summary_type='quiz').first()
            if quiz_summary:
                quiz_summary.summary_text = new_quiz_text
            else:
                quiz_summary = Summary(book_id=book_id, summary_text=new_quiz_text, summary_type='quiz')
                db.session.add(quiz_summary)
            
            db.session.commit()
            flash(f"Successfully generated {count} new quiz questions.", "success")
        except Exception as e:
            db.session.rollback()
            flash(f"Error regenerating quiz: {str(e)}", "danger")
            
        return redirect(url_for('view_book', book_id=book_id))

    @app.route('/api/chat', methods=['POST'])
    def chat_api():
        data = request.get_json()
        if not data or 'message' not in data:
            return jsonify({'response': 'Please provide a message.'}), 400
            
        user_message = data['message'].lower()
        
        # Simple rule-based bot
        if 'hello' in user_message or 'hi' in user_message:
            response = "Hello! I'm the SummApp assistant. How can I help you today?"
        elif 'upload' in user_message or 'how' in user_message:
            response = "To upload a document, go to the 'Summarize' page from the navigation bar. You can drag and drop your .txt, .pdf, or .docx file there."
        elif 'flashcard' in user_message or 'study' in user_message:
            response = "Flashcards are a great way to study! When uploading a document, check the 'Flashcards' option. The AI will extract key points and turn them into Q&A pairs."
        elif 'mindmap' in user_message:
            response = "You can generate a mindmap by selecting the 'Mindmap' option during upload. It will visually represent the key concepts from your text."
        elif 'admin' in user_message:
            response = "If you have admin privileges, you can click the 'Admin' button in the navbar to moderate content and manage users."
        else:
            response = "I'm a simple bot, but I can help you with uploading documents, generating flashcards, or using mindmaps. What would you like to know?"
            
        return jsonify({'response': response})
