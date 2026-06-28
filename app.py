"""
Main Flask application — Secure LLM Q&A Web App
"""
import os
import uuid
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

from flask import (Flask, render_template, redirect, url_for,
                   request, flash, jsonify, abort)
from flask_login import (LoginManager, login_user, logout_user,
                         login_required, current_user)
from werkzeug.utils import secure_filename

from models.models import db, User, Document, Question, Answer, Feedback
from models.parser import parse_pdf, parse_excel_for_questions, chunk_text
from models.embedder import embed_and_store, retrieve_relevant_chunks, delete_collection
from models.llm import generate_answer, list_available_models

# ── App setup ────────────────────────────────────────────────────────────────
app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key')
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL', 'sqlite:///llm_qa.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.getenv('UPLOAD_FOLDER', 'uploads')
app.config['MAX_CONTENT_LENGTH'] = int(os.getenv('MAX_CONTENT_LENGTH', 52428800))
app.config['CHROMA_PATH'] = os.getenv('CHROMA_PATH', 'embeddings')

ALLOWED_EXTENSIONS = {'pdf', 'xls', 'xlsx'}

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['CHROMA_PATH'], exist_ok=True)

db.init_app(app)

login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message_category = 'info'


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_file_type(filename):
    ext = filename.rsplit('.', 1)[1].lower()
    return 'pdf' if ext == 'pdf' else 'excel'


# ── Auth routes ───────────────────────────────────────────────────────────────
@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))


@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')

        if not all([username, email, password]):
            flash('All fields are required.', 'danger')
        elif password != confirm:
            flash('Passwords do not match.', 'danger')
        elif User.query.filter_by(username=username).first():
            flash('Username already taken.', 'danger')
        elif User.query.filter_by(email=email).first():
            flash('Email already registered.', 'danger')
        else:
            user = User(username=username, email=email)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            flash('Account created! Please log in.', 'success')
            return redirect(url_for('login'))

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        remember = bool(request.form.get('remember'))

        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user, remember=remember)
            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        flash('Invalid username or password.', 'danger')

    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))


# ── Dashboard ─────────────────────────────────────────────────────────────────
@app.route('/dashboard')
@login_required
def dashboard():
    docs = Document.query.filter_by(user_id=current_user.id).order_by(
        Document.uploaded_at.desc()).limit(5).all()
    recent_questions = (Question.query
                        .filter_by(user_id=current_user.id)
                        .order_by(Question.asked_at.desc())
                        .limit(5).all())
    doc_count = Document.query.filter_by(user_id=current_user.id).count()
    qa_count = Question.query.filter_by(user_id=current_user.id).count()
    return render_template('dashboard.html',
                           docs=docs,
                           recent_questions=recent_questions,
                           doc_count=doc_count,
                           qa_count=qa_count)


# ── Upload ────────────────────────────────────────────────────────────────────
@app.route('/upload', methods=['GET', 'POST'])
@login_required
def upload():
    if request.method == 'POST':
        if 'file' not in request.files:
            flash('No file selected.', 'danger')
            return redirect(request.url)

        file = request.files['file']
        if file.filename == '':
            flash('No file selected.', 'danger')
            return redirect(request.url)

        if not allowed_file(file.filename):
            flash('Unsupported file type. Upload PDF, XLS, or XLSX.', 'danger')
            return redirect(request.url)

        original_name = secure_filename(file.filename)
        unique_name = f"{uuid.uuid4().hex}_{original_name}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], unique_name)
        file.save(filepath)

        file_type = get_file_type(original_name)
        file_size = os.path.getsize(filepath)
        collection_name = f"user{current_user.id}_doc_{uuid.uuid4().hex[:8]}"

        doc = Document(
            user_id=current_user.id,
            filename=unique_name,
            original_name=original_name,
            file_type=file_type,
            file_size=file_size,
            status='processing',
            chroma_collection=collection_name
        )
        db.session.add(doc)
        db.session.commit()

        try:
            if file_type == 'pdf':
                pages = parse_pdf(filepath)
                doc.page_count = len(pages)
                chunks = chunk_text(pages)
                count = embed_and_store(chunks, collection_name,
                                        doc.id, app.config['CHROMA_PATH'])
                doc.chunk_count = count
                doc.status = 'ready'

            else:
                # Excel — store as-is; questions extracted on demand
                doc.page_count = 1
                doc.status = 'ready'

            db.session.commit()
            flash(f'"{original_name}" uploaded and processed successfully!', 'success')

        except Exception as e:
            doc.status = 'error'
            db.session.commit()
            flash(f'Error processing file: {str(e)}', 'danger')

        return redirect(url_for('documents'))

    return render_template('upload.html')


# ── Documents list ─────────────────────────────────────────────────────────────
@app.route('/documents')
@login_required
def documents():
    docs = Document.query.filter_by(user_id=current_user.id).order_by(
        Document.uploaded_at.desc()).all()
    return render_template('documents.html', docs=docs)


@app.route('/documents/delete/<int:doc_id>', methods=['POST'])
@login_required
def delete_document(doc_id):
    doc = Document.query.filter_by(id=doc_id, user_id=current_user.id).first_or_404()
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], doc.filename)
    if os.path.exists(filepath):
        os.remove(filepath)
    delete_collection(doc.chroma_collection, app.config['CHROMA_PATH'])
    db.session.delete(doc)
    db.session.commit()
    flash('Document deleted.', 'success')
    return redirect(url_for('documents'))


# ── Adhoc Q&A ─────────────────────────────────────────────────────────────────
@app.route('/ask', methods=['GET', 'POST'])
@login_required
def ask():
    docs = Document.query.filter_by(user_id=current_user.id, file_type='pdf',
                                     status='ready').all()
    result = None

    if request.method == 'POST':
        question_text = request.form.get('question', '').strip()
        doc_id = request.form.get('document_id')

        if not question_text:
            flash('Please enter a question.', 'danger')
        elif not doc_id:
            flash('Please select a document.', 'danger')
        else:
            doc = Document.query.filter_by(id=doc_id, user_id=current_user.id).first()
            if not doc:
                abort(403)

            chunks = retrieve_relevant_chunks(
                question_text, doc.chroma_collection,
                app.config['CHROMA_PATH'], top_k=5
            )
            llm_result = generate_answer(question_text, chunks)

            q = Question(user_id=current_user.id, document_id=doc.id,
                         question_text=question_text, source_type='adhoc')
            db.session.add(q)
            db.session.flush()

            pages_str = ",".join(str(p) for p in llm_result['pages_used'])
            a = Answer(
                question_id=q.id,
                answer_text=llm_result['answer'],
                confidence_score=llm_result['confidence_score'],
                source_document=doc.original_name,
                source_pages=pages_str,
                llm_model=os.getenv('OLLAMA_MODEL', 'llama3')
            )
            db.session.add(a)
            db.session.commit()

            result = {
                'question': question_text,
                'answer': llm_result['answer'],
                'confidence': llm_result['confidence_score'],
                'source_doc': doc.original_name,
                'pages': llm_result['pages_used'],
                'answer_id': a.id
            }

    return render_template('ask.html', docs=docs, result=result)


# ── Excel Q&A batch ───────────────────────────────────────────────────────────
@app.route('/batch', methods=['GET', 'POST'])
@login_required
def batch():
    pdf_docs = Document.query.filter_by(user_id=current_user.id, file_type='pdf',
                                         status='ready').all()
    excel_docs = Document.query.filter_by(user_id=current_user.id, file_type='excel',
                                           status='ready').all()
    results = []

    if request.method == 'POST':
        excel_doc_id = request.form.get('excel_doc_id')
        pdf_doc_id = request.form.get('pdf_doc_id')

        if not excel_doc_id or not pdf_doc_id:
            flash('Please select both an Excel file and a PDF document.', 'danger')
        else:
            excel_doc = Document.query.filter_by(id=excel_doc_id,
                                                   user_id=current_user.id).first()
            pdf_doc = Document.query.filter_by(id=pdf_doc_id,
                                                user_id=current_user.id).first()
            if not excel_doc or not pdf_doc:
                abort(403)

            excel_path = os.path.join(app.config['UPLOAD_FOLDER'], excel_doc.filename)
            questions = parse_excel_for_questions(excel_path)

            if not questions:
                flash('No questions found in the Excel file.', 'warning')
            else:
                for q_text in questions:
                    chunks = retrieve_relevant_chunks(
                        q_text, pdf_doc.chroma_collection,
                        app.config['CHROMA_PATH'], top_k=5
                    )
                    llm_result = generate_answer(q_text, chunks)

                    q = Question(user_id=current_user.id, document_id=pdf_doc.id,
                                 question_text=q_text, source_type='excel')
                    db.session.add(q)
                    db.session.flush()

                    pages_str = ",".join(str(p) for p in llm_result['pages_used'])
                    a = Answer(
                        question_id=q.id,
                        answer_text=llm_result['answer'],
                        confidence_score=llm_result['confidence_score'],
                        source_document=pdf_doc.original_name,
                        source_pages=pages_str,
                        llm_model=os.getenv('OLLAMA_MODEL', 'llama3')
                    )
                    db.session.add(a)
                    db.session.flush()

                    results.append({
                        'question': q_text,
                        'answer': llm_result['answer'],
                        'confidence': llm_result['confidence_score'],
                        'source_doc': pdf_doc.original_name,
                        'pages': llm_result['pages_used'],
                        'answer_id': a.id
                    })

                db.session.commit()
                flash(f'Processed {len(results)} questions successfully.', 'success')

    return render_template('batch.html', pdf_docs=pdf_docs,
                           excel_docs=excel_docs, results=results)


# ── History ───────────────────────────────────────────────────────────────────
@app.route('/history')
@login_required
def history():
    page = request.args.get('page', 1, type=int)
    questions = (Question.query
                 .filter_by(user_id=current_user.id)
                 .order_by(Question.asked_at.desc())
                 .paginate(page=page, per_page=10, error_out=False))
    return render_template('history.html', questions=questions)


# ── Feedback ──────────────────────────────────────────────────────────────────
@app.route('/feedback/<int:answer_id>', methods=['POST'])
@login_required
def submit_feedback(answer_id):
    answer = Answer.query.get_or_404(answer_id)
    # Verify ownership
    if answer.question.user_id != current_user.id:
        abort(403)

    is_correct_val = request.form.get('is_correct')
    edited_answer = request.form.get('edited_answer', '').strip()

    # Remove existing feedback from this user for this answer
    Feedback.query.filter_by(answer_id=answer_id, user_id=current_user.id).delete()

    fb = Feedback(
        answer_id=answer_id,
        user_id=current_user.id,
        is_correct=(is_correct_val == 'true') if is_correct_val is not None else None,
        edited_answer=edited_answer or None
    )
    db.session.add(fb)

    if edited_answer:
        answer.answer_text = edited_answer

    db.session.commit()
    flash('Feedback saved.', 'success')

    next_page = request.form.get('next', url_for('history'))
    return redirect(next_page)


# ── API endpoints (AJAX) ──────────────────────────────────────────────────────
@app.route('/api/models')
@login_required
def api_models():
    return jsonify({'models': list_available_models()})


@app.route('/api/answer/<int:answer_id>')
@login_required
def api_answer(answer_id):
    answer = Answer.query.get_or_404(answer_id)
    if answer.question.user_id != current_user.id:
        abort(403)
    return jsonify({
        'id': answer.id,
        'answer_text': answer.answer_text,
        'confidence_score': answer.confidence_score,
        'source_document': answer.source_document,
        'source_pages': answer.source_pages,
        'generated_at': answer.generated_at.isoformat()
    })


# ── Bootstrap ─────────────────────────────────────────────────────────────────
with app.app_context():
    db.create_all()

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
