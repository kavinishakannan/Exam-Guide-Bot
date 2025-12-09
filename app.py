from datetime import datetime
import re

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    jsonify,
)
import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash

from config import config
import google.generativeai as genai


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = config.SECRET_KEY

    gemini_model = None
    if config.GEMINI_API_KEY:
        try:
            genai.configure(api_key=config.GEMINI_API_KEY)
            gemini_model = genai.GenerativeModel("models/gemini-2.5-flash")
        except Exception as exc:
            app.logger.warning("Failed to initialize Gemini model: %s", exc)

    def get_db():
        return mysql.connector.connect(
            host=config.DB_HOST,
            user=config.DB_USER,
            password=config.DB_PASSWORD,
            database=config.DB_NAME,
            auth_plugin="mysql_native_password",
        )

    def current_user():
        user_id = session.get("user_id")
        role = session.get("role")
        if not user_id:
            return None
        conn = get_db()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM users WHERE id=%s", (user_id,))
        user = cur.fetchone()
        cur.close()
        conn.close()
        return user

    def login_required(role=None):
        def decorator(fn):
            def wrapper(*args, **kwargs):
                if "user_id" not in session:
                    return redirect(url_for("welcome"))
                if role and session.get("role") != role:
                    flash("You are not authorized to access this page.", "danger")
                    return redirect(url_for("welcome"))
                return fn(*args, **kwargs)

            wrapper.__name__ = fn.__name__
            return wrapper

        return decorator

    @app.route("/")
    def welcome():
        return render_template("welcome.html")

    def ask_gemini(prompt: str):
        """Fallback to Gemini LLM for broader answers."""
        if not gemini_model or not prompt or not prompt.strip():
            return None
        try:
            instruction = (
                "You are Exam Guide Bot, a friendly academic assistant for college students. "
                "Provide clear, concise explanations, short code snippets when asked for programs, "
                "and be encouraging. Use markdown formatting where it improves readability."
            )
            full_prompt = f"{instruction}\n\nQuestion: {prompt.strip()}\n\nAnswer:"
            response = gemini_model.generate_content(
                full_prompt,
                generation_config=genai.types.GenerationConfig(
                    temperature=0.4,
                    max_output_tokens=1024,
                ),
            )

            candidates = getattr(response, "candidates", None)
            if not candidates:
                return None

            for candidate in candidates:
                finish_reason = str(getattr(candidate, "finish_reason", "")).upper()
                if finish_reason == "SAFETY":
                    continue
                content = getattr(candidate, "content", None)
                if not content:
                    continue
                parts = []
                for part in getattr(content, "parts", []):
                    text_value = getattr(part, "text", None)
                    if text_value:
                        parts.append(text_value)
                if parts:
                    combined = "\n".join(parts).strip()
                    if combined:
                        return combined
            return None
        except Exception as exc:
            app.logger.warning("Gemini response failed: %s", exc)
            return None

    @app.route("/register/<role>", methods=["GET", "POST"])
    def register(role):
        if role not in ("admin", "student"):
            return redirect(url_for("welcome"))
        if request.method == "POST":
            name = request.form.get("name")
            email = request.form.get("email")
            password = request.form.get("password")
            hashed = generate_password_hash(password)

            conn = get_db()
            cur = conn.cursor()

            if role == "admin":
                admin_code = request.form.get("admin_code")
                if admin_code != config.ADMIN_SECRET_CODE:
                    flash("Invalid admin secret code.", "danger")
                    return render_template("register.html", role=role)
                cur.execute(
                    """
                    INSERT INTO users (name, email, password, role, created_at)
                    VALUES (%s, %s, %s, 'admin', %s)
                    """,
                    (name, email, hashed, datetime.utcnow()),
                )
            else:
                register_no = request.form.get("register_no")
                department = request.form.get("department")
                year = request.form.get("year")
                batch = request.form.get("batch")
                semester = request.form.get("semester")
                cur.execute(
                    """
                    INSERT INTO users
                    (name, email, password, role, register_no, department, year, batch, semester, created_at)
                    VALUES (%s, %s, %s, 'student', %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        name,
                        email,
                        hashed,
                        register_no,
                        department,
                        year,
                        batch,
                        semester,
                        datetime.utcnow(),
                    ),
                )
            conn.commit()
            cur.close()
            conn.close()
            flash("Registration successful. Please login.", "success")
            return redirect(url_for("login", role=role))

        return render_template("register.html", role=role)

    @app.route("/login/<role>", methods=["GET", "POST"])
    def login(role):
        if role not in ("admin", "student"):
            return redirect(url_for("welcome"))
        if request.method == "POST":
            email = request.form.get("email")
            password = request.form.get("password")

            conn = get_db()
            cur = conn.cursor(dictionary=True)
            cur.execute(
                "SELECT * FROM users WHERE email=%s AND role=%s", (email, role)
            )
            user = cur.fetchone()
            cur.close()
            conn.close()

            if not user or not check_password_hash(user["password"], password):
                flash("Invalid credentials.", "danger")
                return render_template("login.html", role=role)

            session["user_id"] = user["id"]
            session["role"] = user["role"]

            if role == "admin":
                return redirect(url_for("admin_dashboard"))
            else:
                return redirect(url_for("student_dashboard"))

        return render_template("login.html", role=role)

    @app.route("/logout")
    def logout():
        session.clear()
        flash("You have been logged out.", "info")
        return redirect(url_for("welcome"))

    # ----------------- Admin views -----------------

    @app.route("/admin/dashboard")
    @login_required(role="admin")
    def admin_dashboard():
        conn = get_db()
        cur = conn.cursor(dictionary=True)

        cur.execute("SELECT COUNT(*) AS total_students FROM users WHERE role='student'")
        total_students = cur.fetchone()["total_students"]

        cur.execute("SELECT COUNT(*) AS total_subjects FROM subjects")
        total_subjects = cur.fetchone()["total_subjects"]

        cur.execute("SELECT COUNT(*) AS total_materials FROM materials")
        total_materials = cur.fetchone()["total_materials"]

        cur.execute("SELECT COUNT(*) AS total_requests FROM requests")
        total_requests = cur.fetchone()["total_requests"]

        cur.close()
        conn.close()

        return render_template(
            "admin_dashboard.html",
            total_students=total_students,
            total_subjects=total_subjects,
            total_materials=total_materials,
            total_requests=total_requests,
        )

    @app.route("/admin/subjects", methods=["GET", "POST"])
    @login_required(role="admin")
    def manage_subjects():
        semester = request.args.get("semester", type=int) or 1
        conn = get_db()
        cur = conn.cursor(dictionary=True)

        if request.method == "POST":
            action = request.form.get("action")
            if action == "add":
                sub_sem = request.form.get("semester", type=int)
                subject_name = request.form.get("subject_name")
                cur.execute(
                    "INSERT INTO subjects (semester, subject_name) VALUES (%s, %s)",
                    (sub_sem, subject_name),
                )
                conn.commit()
                flash("Subject added.", "success")
            elif action == "edit":
                sub_id = request.form.get("id", type=int)
                subject_name = request.form.get("subject_name")
                status = request.form.get("status", "active")
                cur.execute(
                    """
                    UPDATE subjects
                    SET subject_name=%s, status=%s
                    WHERE id=%s
                    """,
                    (subject_name, status, sub_id),
                )
                conn.commit()
                flash("Subject updated.", "success")
            elif action == "delete":
                sub_id = request.form.get("id", type=int)
                cur.execute("DELETE FROM subjects WHERE id=%s", (sub_id,))
                conn.commit()
                flash("Subject deleted.", "info")

        cur.execute(
            "SELECT * FROM subjects WHERE semester=%s ORDER BY subject_name ASC",
            (semester,),
        )
        subjects = cur.fetchall()

        cur.close()
        conn.close()

        return render_template(
            "admin_subjects.html", semester=semester, subjects=subjects
        )

    @app.route("/admin/materials", methods=["GET", "POST"])
    @login_required(role="admin")
    def manage_materials():
        conn = get_db()
        cur = conn.cursor(dictionary=True)

        if request.method == "POST":
            action = request.form.get("action")
            if action == "add":
                semester = request.form.get("semester", type=int)
                subject = request.form.get("subject")
                unit = request.form.get("unit", type=int)
                title = request.form.get("title")
                content = request.form.get("content")
                pdf_url = request.form.get("pdf_url")
                video_url = request.form.get("video_url")
                cur.execute(
                    """
                    INSERT INTO materials
                    (semester, subject, unit, title, content, pdf_url, video_url)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (semester, subject, unit, title, content, pdf_url, video_url),
                )
                conn.commit()
                flash("Material added.", "success")
            elif action == "edit":
                mat_id = request.form.get("id", type=int)
                title = request.form.get("title")
                content = request.form.get("content")
                pdf_url = request.form.get("pdf_url")
                video_url = request.form.get("video_url")
                cur.execute(
                    """
                    UPDATE materials
                    SET title=%s, content=%s, pdf_url=%s, video_url=%s
                    WHERE id=%s
                    """,
                    (title, content, pdf_url, video_url, mat_id),
                )
                conn.commit()
                flash("Material updated.", "success")
            elif action == "delete":
                mat_id = request.form.get("id", type=int)
                cur.execute("DELETE FROM materials WHERE id=%s", (mat_id,))
                conn.commit()
                flash("Material deleted.", "info")

        semester_filter = request.args.get("semester", type=int)
        if semester_filter:
            cur.execute(
                "SELECT * FROM materials WHERE semester=%s ORDER BY subject, unit",
                (semester_filter,),
            )
        else:
            cur.execute("SELECT * FROM materials ORDER BY semester, subject, unit")
        materials = cur.fetchall()

        # For selecting subjects reliably when adding materials
        cur.execute(
            "SELECT id, semester, subject_name FROM subjects ORDER BY semester, subject_name"
        )
        subjects = cur.fetchall()

        cur.execute("SELECT DISTINCT semester FROM subjects ORDER BY semester")
        semesters = [row["semester"] for row in cur.fetchall()]

        cur.close()
        conn.close()

        return render_template(
            "admin_materials.html",
            materials=materials,
            semesters=semesters,
            semester_filter=semester_filter,
            subjects=subjects,
        )

    @app.route("/admin/requests", methods=["GET", "POST"])
    @login_required(role="admin")
    def admin_requests():
        conn = get_db()
        cur = conn.cursor(dictionary=True)
        if request.method == "POST":
            req_id = request.form.get("id", type=int)
            cur.execute(
                "UPDATE requests SET status='resolved' WHERE id=%s",
                (req_id,),
            )
            conn.commit()
            flash("Request marked as resolved.", "success")

        status_filter = request.args.get("status", "all")
        if status_filter == "pending":
            cur.execute(
                """
                SELECT r.*, u.name AS student_name, u.email AS student_email
                FROM requests r
                JOIN users u ON r.student_id = u.id
                WHERE r.status='pending'
                ORDER BY r.created_at DESC
                """
            )
        elif status_filter == "resolved":
            cur.execute(
                """
                SELECT r.*, u.name AS student_name, u.email AS student_email
                FROM requests r
                JOIN users u ON r.student_id = u.id
                WHERE r.status='resolved'
                ORDER BY r.created_at DESC
                """
            )
        else:
            cur.execute(
                """
                SELECT r.*, u.name AS student_name, u.email AS student_email
                FROM requests r
                JOIN users u ON r.student_id = u.id
                ORDER BY r.created_at DESC
                """
            )
        requests_rows = cur.fetchall()
        cur.close()
        conn.close()

        return render_template(
            "admin_requests.html",
            requests_rows=requests_rows,
            status_filter=status_filter,
        )

    @app.route("/admin/users")
    @login_required(role="admin")
    def admin_users():
        """View all registered users with basic details."""
        conn = get_db()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT id, name, email, role, register_no, department, year, batch, semester, created_at
            FROM users
            ORDER BY role DESC, created_at DESC
            """
        )
        users = cur.fetchall()
        cur.close()
        conn.close()
        return render_template("admin_users.html", users=users)

    # ----------------- Student views -----------------

    @app.route("/student/dashboard")
    @login_required(role="student")
    def student_dashboard():
        return render_template("student_dashboard.html")

    @app.route("/student/subjects/<int:semester>")
    @login_required(role="student")
    def student_subjects(semester):
        conn = get_db()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT * FROM subjects WHERE semester=%s ORDER BY subject_name ASC",
            (semester,),
        )
        subjects = cur.fetchall()
        cur.close()
        conn.close()
        return render_template(
            "student_subjects.html", semester=semester, subjects=subjects
        )

    @app.route("/student/subject/<int:subject_id>")
    @login_required(role="student")
    def student_subject_units(subject_id):
        conn = get_db()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM subjects WHERE id=%s", (subject_id,))
        subject = cur.fetchone()
        cur.close()
        conn.close()
        if not subject:
            flash("Subject not found.", "danger")
            return redirect(url_for("student_dashboard"))
        units = [1, 2, 3, 4, 5]
        return render_template(
            "student_units.html", subject=subject, units=units
        )

    @app.route("/student/materials/<int:subject_id>/<int:unit>")
    @login_required(role="student")
    def student_unit_material(subject_id, unit):
        conn = get_db()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM subjects WHERE id=%s", (subject_id,))
        subject = cur.fetchone()
        if not subject:
            cur.close()
            conn.close()
            flash("Subject not found.", "danger")
            return redirect(url_for("student_dashboard"))

        cur.execute(
            """
            SELECT * FROM materials
            WHERE semester=%s AND subject=%s AND unit=%s
            ORDER BY created_at DESC
            """,
            (subject["semester"], subject["subject_name"], unit),
        )
        materials = cur.fetchall()

        # Ignore generic seeded placeholders like
        # "Key points of <subject> – Unit <n>: definitions, formulas, examples..."
        # and only treat admin-added materials as real notes.
        real_materials = []
        for m in materials:
            content = m.get("content") or ""
            if not content.startswith("Key points of "):
                real_materials.append(m)

        if real_materials:
            materials = real_materials
        else:
            materials = []
        cur.close()
        conn.close()

        return render_template(
            "student_materials.html",
            subject=subject,
            unit=unit,
            materials=materials,
        )

    @app.route("/student/request", methods=["POST"])
    @login_required(role="student")
    def create_request():
        student = current_user()
        semester = request.form.get("semester", type=int)
        subject = request.form.get("subject")
        unit = request.form.get("unit", type=int)
        message = request.form.get(
            "message",
            "Requesting material for subject/unit that is not yet available.",
        )
        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO requests (student_id, semester, subject, unit, message, status)
            VALUES (%s, %s, %s, %s, %s, 'pending')
            """,
            (student["id"], semester, subject, unit, message),
        )
        conn.commit()
        cur.close()
        conn.close()
        flash("Your request has been sent to admin.", "success")

        # If coming from a specific subject/unit page, redirect back there; otherwise go to dashboard
        subject_id = request.form.get("subject_id", type=int)
        if subject_id and unit:
            return redirect(
                url_for("student_unit_material", subject_id=subject_id, unit=unit)
            )
        return redirect(url_for("student_dashboard"))

    # ----------------- Chatbot API -----------------

    @app.route("/chatbot", methods=["POST"])
    @login_required(role="student")
    def chatbot():
        data = request.get_json() or {}
        message = data.get("message", "").strip()
        if not message:
            return jsonify(
                {
                    "reply": (
                        "Hi! I’m the Exam Guide Bot. You can ask me about units, subjects, "
                        "or general academic concepts. For example: "
                        "\"What is Unit 3 of Data Structures?\" or \"What is Machine Learning?\""
                    )
                }
            )

        text = message.lower()

        # --------- Default conversational responses (greetings, help, small talk) ----------
        greetings = [
            "hi",
            "hello",
            "hey",
            "good morning",
            "good afternoon",
            "good evening",
            "what's up",
            "whats up",
            "is anyone there",
        ]
        how_are_you = ["how are you", "how's your day", "hows your day"]
        thanks = ["thank you", "thanks", "thanks a lot"]
        goodbyes = ["bye", "good night", "see you", "take care", "have a nice day"]
        help_words = [
            "i need help",
            "can you help me",
            "what can you help me with",
            "i am confused",
            "show me options",
            "help",
        ]
        identity_questions = [
            "who are you",
            "what are you",
            "are you a bot",
            "what can you do",
        ]

        def contains_any(phrases):
            for phrase in phrases:
                pattern = r"\b" + re.escape(phrase) + r"\b"
                if re.search(pattern, text):
                    return True
            return False

        if contains_any(greetings) or contains_any(how_are_you):
            reply = (
                "👋 Welcome to Exam Guide Bot!\n"
                "I’m here to help you with unit-wise notes and simple explanations of academic concepts.\n"
                "Ask me things like \"What is Machine Learning?\" or \"What is Unit 3 of Data Structures?\""
            )
            return jsonify({"reply": reply})

        if contains_any(identity_questions):
            reply = (
                "I’m the Exam Guide Bot, a focused study assistant created to support your classroom learning.\n\n"
                "What I am and what I do:\n"
                "- I’m a **bot** that connects to your college’s materials stored in the database.\n"
                "- I read unit-wise notes, subject lists, and materials added by your admin.\n"
                "- I combine that with built‑in academic knowledge to explain important concepts.\n\n"
                "I can’t replace your teacher or full textbooks, but I’m very good for:\n"
                "- Quick revision before tests.\n"
                "- Getting simple definitions and overviews.\n"
                "- Checking whether a unit’s material is already uploaded or still missing."
            )
            return jsonify({"reply": reply})

        if contains_any(help_words):
            reply = (
                "Sure, I’m here to help you study smarter, not harder. 🙂\n\n"
                "You can ask me to:\n"
                "- **Explain an academic concept** – e.g., \"What is Artificial Intelligence?\", "
                "\"What is Probability?\".\n"
                "- **Summarize a unit** – e.g., \"Give me key points of Unit 2 of Web Technologies\".\n"
                "- **Check materials** – I’ll look into your database and tell you whether notes already\n"
                "  exist for that subject and unit.\n\n"
                "If I don’t find something, I’ll clearly say so and you can use the **Request Materials**\n"
                "section in your Student Dashboard to inform your admin."
            )
            return jsonify({"reply": reply})

        if contains_any(thanks):
            reply = (
                "You’re welcome! 😊\n"
                "Keep asking your doubts whenever you revise. Regular small questions and clarifications\n"
                "help you remember concepts much better during exams."
            )
            return jsonify({"reply": reply})

        if contains_any(goodbyes):
            reply = (
                "Bye! 👋 All the best for your studies and exams.\n"
                "Before any test, you can quickly come back, open your units, and ask me to recap\n"
                "important definitions, formulas, and concepts."
            )
            return jsonify({"reply": reply})

        # --------- Default academic Q&A for common questions ----------
        faq_answers = {
            # AI / ML / Data
            "what is artificial intelligence": "Artificial Intelligence (AI) is the field of computer science that focuses on building systems that can perform tasks which normally require human intelligence, such as reasoning, learning, and decision‑making.",
            "what is ai": "Artificial Intelligence (AI) is the field of computer science that focuses on building systems that can perform tasks which normally require human intelligence, such as reasoning, learning, and decision‑making.",
            "what is machine learning": "Machine Learning is a subset of AI where systems learn patterns from data to make predictions or decisions without being explicitly programmed for every rule.",
            "what is deep learning": "Deep Learning is a branch of Machine Learning that uses multi‑layered neural networks to automatically learn complex features from large amounts of data.",
            "what is neural network": "A Neural Network is a computational model inspired by the human brain, made of interconnected nodes (neurons) arranged in layers to process inputs and learn representations.",
            "what is data science": "Data Science combines statistics, programming, and domain knowledge to extract meaningful insights and knowledge from data for decision‑making.",
            "what is big data": "Big Data refers to very large and complex data sets that are difficult to store, process, and analyze using traditional data processing tools.",
            "what is a dataset": "A dataset is a collection of related data, often organized in tables or files, used for analysis, training models, or experimentation.",
            "what is training and testing": "Training is the phase where a model learns from labelled data, while testing is the phase where the trained model is evaluated on unseen data to check its performance.",
            "what is supervised learning": "Supervised Learning is a type of Machine Learning where the model is trained using input data along with correct output labels.",
            "what is unsupervised learning": "Unsupervised Learning deals with unlabelled data; the goal is to find hidden patterns or groupings, such as clustering.",
            "what is reinforcement learning": "Reinforcement Learning is a learning paradigm where an agent learns by interacting with an environment and receiving rewards or penalties for its actions.",
            "what is a model": "In Machine Learning, a model is a mathematical representation that captures patterns in data and can make predictions on new inputs.",
            # CS / Programming
            "what is an algorithm": "An algorithm is a finite, step‑by‑step procedure or set of rules to solve a specific problem or perform a computation.",
            "what is a data structure": "A data structure is a way of organizing and storing data in memory so that it can be accessed and modified efficiently (e.g., arrays, lists, stacks, trees).",
            "what is a compiler": "A compiler is a program that translates source code written in a high‑level language into machine code or an intermediate form.",
            "what is a variable": "A variable is a named storage location in a program that holds a value which can change during execution.",
            "what is a function": "A function is a reusable block of code that performs a specific task and can be called from different parts of a program.",
            "what is oop": "OOP (Object Oriented Programming) is a programming paradigm based on objects that contain data and methods, focusing on concepts like encapsulation, inheritance, and polymorphism.",
            "what is encapsulation": "Encapsulation is the OOP concept of bundling data and the methods that operate on that data, and restricting direct access to some components.",
            "what is inheritance": "Inheritance is an OOP mechanism where one class (child) acquires the properties and behaviors of another class (parent).",
            "what is polymorphism": "Polymorphism in OOP allows the same interface or function name to behave differently based on the object or data type.",
            "what is abstraction": "Abstraction means focusing on essential features of an object while hiding the internal implementation details.",
            "what is a database": "A database is an organized collection of structured data that can be easily accessed, managed, and updated.",
            "what is sql": "SQL (Structured Query Language) is a standard language used to manage and manipulate relational databases.",
            "what is a web application": "A web application is a software application that runs on a web server and is accessed through a web browser over a network.",
            # Physics
            "what is physics": "Physics is the branch of science that studies matter, energy, and the fundamental forces of nature and how they interact.",
            "what is force": "Force is a push or pull on an object that can change its state of motion; it is measured in newtons (N).",
            "what is energy": "Energy is the capacity to do work; it exists in many forms such as kinetic, potential, thermal, and electrical energy.",
            "what is power": "Power is the rate at which work is done or energy is transferred per unit time.",
            "what is work": "In physics, work is done when a force causes displacement of an object in the direction of the force.",
            "what is velocity": "Velocity is the rate of change of displacement with respect to time, and it has both magnitude and direction.",
            "what is acceleration": "Acceleration is the rate of change of velocity with respect to time.",
            "what is newton’s first law": "Newton’s first law (law of inertia) states that an object at rest stays at rest and an object in motion stays in uniform motion unless acted upon by an external force.",
            "what is motion": "Motion is the change in position of an object with respect to time.",
            "what is gravity": "Gravity is the attractive force between two masses; on Earth it pulls objects towards the center of the planet.",
            "what is light": "Light is electromagnetic radiation that is visible to the human eye and also behaves as both a wave and a particle.",
            "what is electricity": "Electricity is the presence and flow of electric charge, used widely for power and electronic devices.",
            # Mathematics
            "what is algebra": "Algebra is a branch of mathematics that uses symbols and letters to represent numbers and relationships between them.",
            "what is calculus": "Calculus is the study of continuous change, focusing on derivatives (rates of change) and integrals (accumulated quantities).",
            "what is a function in maths": "A function in mathematics is a relation that maps each input to exactly one output.",
            "what is a matrix": "A matrix is a rectangular array of numbers arranged in rows and columns, used to represent linear transformations and systems of equations.",
            "what is differentiation": "Differentiation is a calculus operation that finds the derivative, representing the rate of change of a function.",
            "what is integration": "Integration is a calculus operation that finds the integral, representing area under a curve or accumulated quantity.",
            "what is probability": "Probability measures the likelihood of an event occurring, taking values between 0 and 1.",
            "what is statistics": "Statistics is the study of collecting, analyzing, interpreting, and presenting data.",
            "what is a vector": "A vector is a quantity that has both magnitude and direction, such as displacement or velocity.",
            # Chemistry
            "what is an atom": "An atom is the smallest unit of an element that retains its chemical properties, consisting of protons, neutrons, and electrons.",
            "what is a molecule": "A molecule is a group of two or more atoms bonded together, representing the smallest unit of a compound with its properties.",
            "what is a chemical reaction": "A chemical reaction is a process in which substances (reactants) are transformed into new substances (products).",
            "what is ph": "pH is a scale used to measure how acidic or basic a solution is, ranging typically from 0 to 14.",
            "what is an acid": "An acid is a substance that donates hydrogen ions (H+) in solution and usually has a pH less than 7.",
            "what is a base": "A base is a substance that accepts hydrogen ions (H+) or releases hydroxide ions (OH‑) in solution and usually has a pH greater than 7.",
            "what is an element": "An element is a pure substance made of only one type of atom.",
            "what is a compound": "A compound is a substance formed when two or more different elements are chemically bonded together.",
            # Biology
            "what is biology": "Biology is the branch of science that studies living organisms and their interactions with each other and their environments.",
            "what is a cell": "A cell is the basic structural and functional unit of life.",
            "what is dna": "DNA (Deoxyribonucleic Acid) is the molecule that carries genetic information in living organisms.",
            "what is photosynthesis": "Photosynthesis is the process by which green plants convert light energy into chemical energy, producing glucose and oxygen from carbon dioxide and water.",
            "what is respiration": "Respiration is the process by which cells break down food molecules to release energy, usually using oxygen.",
            "what is evolution": "Evolution is the gradual change in heritable characteristics of biological populations over successive generations.",
            "what is an ecosystem": "An ecosystem is a community of living organisms interacting with each other and with their physical environment.",
            # Engineering / CS / IT / OS / Networks
            "what is operating system": "An Operating System (OS) is system software that manages computer hardware and software resources and provides common services for application programs.",
            "what is computer network": "A computer network is a collection of interconnected devices that can communicate and share resources.",
            "what is cloud computing": "Cloud Computing is the delivery of computing services—such as servers, storage, and software—over the internet on demand.",
            "what is cybersecurity": "Cybersecurity is the practice of protecting systems, networks, and data from digital attacks or unauthorized access.",
            "what is a protocol": "A protocol is a set of rules that defines how data is formatted and transmitted between devices in a network.",
            # ECE
            "what is a diode": "A diode is an electronic component that allows current to flow in one direction only.",
            "what is a transistor": "A transistor is a semiconductor device used to amplify or switch electronic signals and electrical power.",
            "what is signal processing": "Signal Processing is the analysis, modification, and synthesis of signals such as sound, images, and scientific measurements.",
            # EEE
            "what is current": "Electric current is the rate of flow of electric charge, measured in amperes (A).",
            "what is voltage": "Voltage is the potential difference between two points in an electric field, driving current flow.",
            "what is resistance": "Resistance is a measure of how much a material opposes the flow of electric current, measured in ohms (Ω).",
            # Mechanical
            "what is thermodynamics": "Thermodynamics is the branch of physics that deals with heat, work, temperature, and the laws governing energy conversion.",
            "what is heat transfer": "Heat Transfer is the movement of thermal energy from one body or material to another due to temperature difference.",
            "what is fluid mechanics": "Fluid Mechanics is the study of fluids (liquids and gases) and the forces acting on them.",
            # Civil
            "what is surveying": "Surveying is the process of measuring and mapping the position, distances, and angles on the Earth’s surface.",
            "what is strength of materials": "Strength of Materials studies how different materials behave under various types of loading, such as tension, compression, and bending.",
            "who is father of mathematics": "Archimedes of Syracuse is widely regarded as the Father of Mathematics because of his foundational contributions to geometry, calculus concepts, and mathematical physics.",
            # Basic Electrical Engineering (BEE)
            "what is current, voltage, and resistance": "Current is the flow of electric charge, voltage is the potential difference that drives the current, and resistance is the opposition offered to current flow in a circuit.",
            "explain ohm’s law": "Ohm’s law states that the current through a conductor between two points is directly proportional to the voltage across the two points, provided the temperature remains constant (V = I × R).",
            "what are series and parallel circuits": "In a series circuit, components are connected end to end so the same current flows through each; in a parallel circuit, components are connected across the same two points so the voltage is the same across each branch.",
            "what are kirchhoff’s laws": "Kirchhoff’s laws include the Current Law (KCL) — the algebraic sum of currents at a node is zero — and the Voltage Law (KVL) — the algebraic sum of voltages around any closed loop is zero.",
            "what is ac and dc": "AC (Alternating Current) changes its direction and magnitude periodically, while DC (Direct Current) flows in a single constant direction.",
            "what is power and energy": "Electric power is the rate at which electrical energy is consumed or generated (P = V × I), and electrical energy is the total work done or power used over time.",
            "what are types of motors": "Common types of motors include DC motors, induction (AC) motors, synchronous motors, and stepper motors.",
            "what is a transformer": "A transformer is an electrical device that transfers electrical energy between two or more circuits through electromagnetic induction, usually used to step voltage up or down.",
            "explain alternator and generator": "An alternator produces alternating current (AC) by electromagnetic induction, commonly used in power stations and vehicles; a generator is a general term for a device that converts mechanical energy into electrical energy (AC or DC).",
            # Engineering Physics (extra)
            "what is newton’s law of motion": "Newton’s laws of motion describe the relationship between a body and the forces acting on it: the law of inertia, F = ma, and action–reaction.",
            "what is friction": "Friction is the resistive force that opposes the relative motion or tendency of such motion between two surfaces in contact.",
            "what is refraction of light": "Refraction is the bending of light as it passes from one medium to another with different refractive index.",
            "what is interference": "Interference is the phenomenon where two or more waves superpose to form a resultant wave of greater, lower, or the same amplitude.",
            "explain semiconductors": "Semiconductors are materials whose electrical conductivity lies between conductors and insulators and can be controlled by doping, temperature, or light (e.g., silicon, germanium).",
            "what is laser": "A LASER (Light Amplification by Stimulated Emission of Radiation) is a device that emits a narrow, coherent, and highly directional beam of light.",
            "what is nanomaterial": "Nanomaterials are materials with at least one dimension in the nanometer range (1–100 nm), exhibiting unique physical and chemical properties.",
            "define electric field": "Electric field is the region around a charged body in which another charge experiences a force, defined as force per unit positive charge.",
            "what is magnetism": "Magnetism is the force of attraction or repulsion produced by moving electric charges or by magnetic materials like iron and magnets.",
            "explain work, energy, and power": "Work is done when a force causes displacement, energy is the capacity to do work, and power is the rate at which work is done.",
            # Engineering Chemistry
            "what is hardness of water": "Hardness of water is the property due to the presence of dissolved calcium and magnesium salts, which prevents soap from lathering easily.",
            "what is ph value": "pH value is a measure of acidity or basicity of a solution, defined as the negative logarithm of hydrogen ion concentration.",
            "what are polymers": "Polymers are large molecules formed by the repeated linking of small units called monomers, e.g., plastics, rubber, and nylon.",
            "what is corrosion": "Corrosion is the gradual deterioration of metals by chemical or electrochemical reaction with their environment, such as rusting of iron.",
            "what is electrochemistry": "Electrochemistry is the branch of chemistry that deals with the relationship between electrical energy and chemical changes, including electrolysis and galvanic cells.",
            "define fuel and its types": "A fuel is a substance that produces heat energy on combustion; common types include solid (coal), liquid (petrol, diesel), and gaseous fuels (LPG, CNG).",
            "what are lubricants": "Lubricants are substances (usually oils or greases) applied between surfaces in relative motion to reduce friction and wear.",
            # Engineering Mathematics / Programming basics (additional overlaps)
            "what is a derivative": "A derivative is a measure of how a function changes as its input changes; it represents the instantaneous rate of change or slope.",
            "what is an integral": "An integral represents the accumulation of quantities, such as area under a curve, and is the inverse operation of differentiation.",
            "explain matrices": "Matrices are rectangular arrays of numbers arranged in rows and columns, used to represent linear equations and transformations.",
            "what is differential equation": "A differential equation is an equation that relates a function with its derivatives and describes many physical processes.",
            "what is vector calculus": "Vector calculus is the branch of mathematics dealing with vector fields and operations like gradient, divergence, and curl.",
            "what is laplace transform": "The Laplace transform is an integral transform that converts a time-domain function into a complex frequency-domain function to simplify analysis.",
            "define probability": "Probability quantifies how likely an event is to occur, taking values between 0 (impossible) and 1 (certain).",
            "what is fourier series": "A Fourier series represents a periodic function as a sum of sines and cosines with different frequencies and amplitudes.",
            # Programming (C / Python / Java) – extended
            "what is data type": "A data type defines the kind of values a variable can hold, such as integer, float, character, string, or boolean.",
            "what is a loop": "A loop is a control structure that repeats a block of code multiple times until a condition is met, such as for, while, or do-while.",
            "what is an array": "An array is a collection of elements of the same type stored at contiguous memory locations and accessed by index.",
            "explain functions": "Functions are reusable blocks of code that perform a specific task and can be called with inputs (parameters) and may return outputs.",
            "what is pointer in c": "A pointer in C is a variable that stores the memory address of another variable, allowing direct memory access and manipulation.",
            "what is inheritance in java or oop": "Inheritance in OOP/Java allows a class to acquire properties and methods of another class, promoting code reuse and hierarchy.",
            "what is exception handling": "Exception handling is a mechanism to gracefully handle runtime errors using constructs like try, catch, and finally blocks.",
            # Data Structures
            "what is a stack": "A stack is a linear data structure that follows the LIFO (Last In, First Out) principle, where insertion and deletion happen at one end (the top).",
            "what is a queue": "A queue is a linear data structure that follows the FIFO (First In, First Out) principle, with insertion at the rear and deletion at the front.",
            "what is a linked list": "A linked list is a sequence of nodes where each node stores data and a pointer to the next (and sometimes previous) node.",
            "what is a tree": "A tree is a hierarchical data structure consisting of nodes with a root at the top and subtrees of children, commonly used to represent structured data.",
            "what is a graph": "A graph is a collection of vertices (nodes) and edges that connect pairs of vertices, used to represent networks and relationships.",
            "what is bfs and dfs": "BFS (Breadth First Search) explores vertices level by level, while DFS (Depth First Search) explores as far as possible along a branch before backtracking.",
            "what is sorting": "Sorting is the process of arranging data in a specific order, such as ascending or descending, using algorithms like bubble sort, quicksort, or mergesort.",
            "what is hashing": "Hashing is a technique that maps data to a fixed-size value (hash code) for fast insertion, deletion, and search in hash tables.",
            # DBMS – extended
            "what is database": "A database is an organized collection of structured data stored and accessed electronically.",
            "what is normalization": "Normalization is the process of organizing database tables to reduce redundancy and improve data integrity.",
            "what is primary key": "A primary key is a column or set of columns that uniquely identifies each row in a table.",
            "what is foreign key": "A foreign key is a column in one table that references the primary key of another table, establishing a relationship between them.",
            "what is join": "A JOIN in SQL combines rows from two or more tables based on a related column between them.",
            "what is transaction": "A transaction is a sequence of database operations that are treated as a single logical unit of work.",
            "what is acid property": "ACID stands for Atomicity, Consistency, Isolation, Durability—properties that guarantee reliable processing of database transactions.",
            # Computer Networks – extended
            "what is osi model": "The OSI model is a conceptual framework with seven layers (Physical to Application) that standardizes network communication functions.",
            "what is tcp/ip": "TCP/IP is a suite of communication protocols used on the internet, with TCP handling reliable transmission and IP handling addressing and routing.",
            "what is ip address": "An IP address is a numerical label assigned to each device connected to a network that uses the Internet Protocol for communication.",
            "what is router and switch": "A router connects multiple networks and routes packets between them; a switch connects devices within the same network and forwards frames based on MAC addresses.",
            "what is dns": "DNS (Domain Name System) translates human-readable domain names (like example.com) into IP addresses used by computers.",
            "what is http and https": "HTTP is the HyperText Transfer Protocol for web communication; HTTPS is HTTP secured with TLS/SSL encryption.",
            "what is packet switching": "Packet switching is a method of data transmission where messages are broken into small packets that are routed independently across a network.",
            # Operating Systems – extended
            "what is a process": "A process is a running instance of a program, with its own memory space and resources.",
            "what is a thread": "A thread is the smallest unit of CPU execution within a process, sharing the same memory but having its own stack and registers.",
            "what is deadlock": "Deadlock is a situation in which a set of processes are blocked because each is waiting for resources held by the others.",
            "what is memory management": "Memory management is the function of an OS that handles allocation, deallocation, and organization of main memory.",
            "what is cpu scheduling": "CPU scheduling is the process of deciding which ready process in memory gets the CPU next.",
            "what is virtualization": "Virtualization is the technique of creating virtual versions of hardware or operating systems so multiple systems can run on a single physical machine.",
            # Digital Electronics
            "what is logic gate": "A logic gate is a basic digital circuit that performs a logical operation (such as AND, OR, NOT) on one or more binary inputs to produce a single output.",
            "explain and, or, not gates": "AND gate outputs 1 only if all inputs are 1; OR gate outputs 1 if any input is 1; NOT gate outputs the complement of its single input.",
            "what is flip-flop": "A flip-flop is a bistable multivibrator that can store one bit of information and is used in memory elements and sequential circuits.",
            "what is binary number system": "The binary number system uses base 2, with only two digits: 0 and 1.",
            "what is boolean algebra": "Boolean algebra is a branch of algebra that deals with variables that have two possible values (true/false or 0/1) and logical operations.",
            # Mechanics / Strength of Materials / Mechanical
            "what is torque": "Torque is the turning effect of a force about an axis, equal to the product of force and perpendicular distance from the axis.",
            "what is stress and strain": "Stress is the internal force per unit area within a material, while strain is the deformation per unit length caused by stress.",
            "what is bending moment": "Bending moment at a section in a beam is the algebraic sum of moments about that section, indicating the bending effect of loads.",
            "what is shear force diagram": "A shear force diagram is a graph showing how shear force varies along the length of a beam.",
            # Thermodynamics
            "what is system and surroundings": "A system is the part of the universe chosen for study, while everything else is the surroundings.",
            "what is entropy": "Entropy is a measure of randomness or disorder in a thermodynamic system.",
            "what is first law of thermodynamics": "The first law of thermodynamics states that energy cannot be created or destroyed, only converted from one form to another (conservation of energy).",
            "what is heat engine": "A heat engine is a device that converts heat energy into mechanical work.",
            "what is refrigeration cycle": "The refrigeration cycle transfers heat from a low-temperature region to a high-temperature region using work input, as in refrigerators and air conditioners.",
            # Mechanical engineering basics
            "what is cnc machine": "A CNC (Computer Numerical Control) machine is a machine tool controlled by a computer that follows coded instructions to manufacture parts.",
            "what is welding": "Welding is a process of joining two materials (usually metals) by melting and fusing them together.",
            "what is casting": "Casting is a manufacturing process where a liquid material is poured into a mold and allowed to solidify into a desired shape.",
            "what is manufacturing process": "A manufacturing process is a series of steps or operations used to transform raw materials into finished products.",
            "what is gear and types": "A gear is a rotating machine element with teeth that transmit torque; common types include spur, helical, bevel, and worm gears.",
            # Electronics & Communication
            "what is modulation": "Modulation is the process of varying a carrier signal in order to transmit information.",
            "what is amplifier": "An amplifier is an electronic device that increases the amplitude of an input signal.",
            "what is antenna": "An antenna is a device used to transmit or receive electromagnetic waves.",
            "what is microprocessor": "A microprocessor is a programmable integrated circuit that contains the functions of a central processing unit (CPU) on a single chip.",
        }

        for key, ans in faq_answers.items():
            if key in text:
                return jsonify({"reply": ans})

        # --------- Gemini fallback for any other question ----------
        gemini_reply = ask_gemini(message)
        if gemini_reply:
            return jsonify({"reply": gemini_reply})

        return jsonify(
            {
                "reply": (
                    "I’m having trouble answering that right now. "
                    "Please try rephrasing your question."
                )
            }
        )

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(debug=True)


