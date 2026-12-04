import random
from string import ascii_uppercase
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from .auth import roles_required
from .extensions import db
from .models import (
    AdminActivity,
    Announcement,
    Exercise,
    ExerciseAttempt,
    ExerciseQuestion,
    LearningCategory,
    Lesson,
    LessonCompletion,
    Quiz,
    QuizAttempt,
    QuizQuestion,
    User,
    utc_now,
)


learning = Blueprint("learning", __name__)


def _category_json(category):
    return {
        "id": category.id,
        "name": category.name,
        "description": category.description,
    }


def _lesson_json(lesson):
    return {
        "id": lesson.id,
        "title": lesson.title,
        "description": lesson.description,
        "difficulty": lesson.difficulty,
        "image_url": lesson.image_url,
        "video_url": lesson.video_url,
        "instructions": lesson.instructions,
        "examples": lesson.examples,
        "category": lesson.category.name,
    }


def _question_json(question):
    return {
        "id": question.id,
        "prompt": question.prompt,
        "options": question.options,
        "image_url": question.image_url,
        "video_url": question.video_url,
    }


def _attempt_answers(questions, answers):
    if not isinstance(answers, dict):
        return None
    valid_ids = {str(question.id) for question in questions}
    if set(answers) - valid_ids:
        return None
    question_map = {str(question.id): question for question in questions}
    if any(
        not isinstance(value, str)
        or value not in question_map[question_id].options
        for question_id, value in answers.items()
    ):
        return None
    return [
        {
            "question_id": question.id,
            "answer": answers.get(str(question.id), ""),
            "correct_answer": question.correct_answer,
            "correct": answers.get(str(question.id), "") == question.correct_answer,
            "explanation": question.explanation,
        }
        for question in questions
    ]


def _audit(action, target_type, target_id=None, changes=None):
    db.session.add(AdminActivity(
        admin_id=current_user.id,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        changes=changes,
    ))


def _valid_media_url(value):
    if value in (None, ""):
        return True
    if not isinstance(value, str) or len(value) > 500:
        return False
    if value.startswith("/static/guide/"):
        return ".." not in value.split("/")
    parsed = urlsplit(value)
    return (
        parsed.scheme in {"http", "https"}
        and bool(parsed.netloc)
        and parsed.username is None
        and parsed.password is None
    )


@learning.get("/platform")
def platform_home():
    return render_template("platform.html")


@learning.get("/api/platform/me")
def platform_me():
    if not current_user.is_authenticated:
        return jsonify({"authenticated": False})
    return jsonify({
        "authenticated": True,
        "id": current_user.id,
        "full_name": current_user.full_name,
        "username": current_user.username,
        "role": current_user.role,
    })


@learning.get("/api/learning/categories")
def categories():
    rows = LearningCategory.query.filter_by(published=True).order_by(
        LearningCategory.name
    ).all()
    return jsonify([_category_json(row) for row in rows])


@learning.get("/api/learning/lessons")
def lessons():
    rows = Lesson.query.join(LearningCategory).filter(
        Lesson.published.is_(True),
        LearningCategory.published.is_(True),
    ).order_by(Lesson.id).all()
    completed = set()
    if current_user.is_authenticated:
        completed = {
            item[0] for item in db.session.query(LessonCompletion.lesson_id).filter_by(
                user_id=current_user.id
            ).all()
        }
    return jsonify([
        {**_lesson_json(row), "completed": row.id in completed}
        for row in rows
    ])


@learning.post("/api/learning/lessons/<int:lesson_id>/complete")
@login_required
def complete_lesson(lesson_id):
    lesson = Lesson.query.join(LearningCategory).filter(
        Lesson.id == lesson_id,
        Lesson.published.is_(True),
        LearningCategory.published.is_(True),
    ).first_or_404()
    completion = LessonCompletion.query.filter_by(
        user_id=current_user.id,
        lesson_id=lesson.id,
    ).first()
    if completion is None:
        db.session.add(LessonCompletion(user_id=current_user.id, lesson_id=lesson.id))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            completion = LessonCompletion.query.filter_by(
                user_id=current_user.id,
                lesson_id=lesson.id,
            ).first()
            if completion is None:
                raise
    return jsonify({"lesson_id": lesson.id, "completed": True})


@learning.get("/api/learning/progress")
@login_required
def progress():
    completed_lessons = LessonCompletion.query.filter_by(
        user_id=current_user.id
    ).count()
    exercise_attempts = ExerciseAttempt.query.filter_by(
        user_id=current_user.id
    ).count()
    quiz_attempts = QuizAttempt.query.filter_by(user_id=current_user.id).all()
    total_lessons = Lesson.query.join(LearningCategory).filter(
        Lesson.published.is_(True), LearningCategory.published.is_(True)
    ).count()
    average_score = (
        sum(attempt.score_percent for attempt in quiz_attempts) / len(quiz_attempts)
        if quiz_attempts else 0
    )
    return jsonify({
        "lessons_completed": completed_lessons,
        "lessons_available": total_lessons,
        "exercises_completed": exercise_attempts,
        "quizzes_taken": len(quiz_attempts),
        "average_quiz_score": round(average_score, 1),
        "recent_quizzes": [
            {
                "quiz_id": attempt.quiz_id,
                "score_percent": attempt.score_percent,
                "passed": attempt.passed,
                "completed_at": attempt.completed_at.isoformat(),
            }
            for attempt in sorted(
                quiz_attempts, key=lambda item: item.completed_at, reverse=True
            )[:5]
        ],
    })


@learning.get("/api/exercises")
def exercises():
    rows = Exercise.query.join(LearningCategory).filter(
        Exercise.published.is_(True), LearningCategory.published.is_(True)
    ).order_by(Exercise.id).all()
    return jsonify([
        {
            "id": exercise.id,
            "title": exercise.title,
            "description": exercise.description,
            "difficulty": exercise.difficulty,
            "category": exercise.category.name,
        }
        for exercise in rows
    ])


@learning.get("/api/exercises/<int:exercise_id>")
def exercise_detail(exercise_id):
    exercise = Exercise.query.join(LearningCategory).filter(
        Exercise.id == exercise_id,
        Exercise.published.is_(True),
        LearningCategory.published.is_(True),
    ).first_or_404()
    questions = ExerciseQuestion.query.filter_by(
        exercise_id=exercise.id
    ).order_by(ExerciseQuestion.position).all()
    return jsonify({
        "id": exercise.id,
        "title": exercise.title,
        "description": exercise.description,
        "questions": [_question_json(question) for question in questions],
    })


@learning.post("/api/exercises/<int:exercise_id>/attempts")
@login_required
def submit_exercise(exercise_id):
    exercise = Exercise.query.join(LearningCategory).filter(
        Exercise.id == exercise_id,
        Exercise.published.is_(True),
        LearningCategory.published.is_(True),
    ).first_or_404()
    payload = request.get_json(silent=True)
    questions = ExerciseQuestion.query.filter_by(exercise_id=exercise.id).all()
    if not questions:
        return jsonify({"error": "This exercise has no questions yet."}), 409
    results = _attempt_answers(questions, payload.get("answers") if isinstance(payload, dict) else None)
    if results is None:
        return jsonify({"error": "Answers must map question IDs to answer text."}), 400
    correct_count = sum(answer["correct"] for answer in results)
    attempt = ExerciseAttempt(
        user_id=current_user.id,
        exercise_id=exercise.id,
        answers={str(answer["question_id"]): answer["answer"] for answer in results},
        correct_count=correct_count,
        total_questions=len(questions),
        score_percent=round(100 * correct_count / len(questions), 1),
    )
    db.session.add(attempt)
    db.session.commit()
    return jsonify({
        "attempt_id": attempt.id,
        "correct_count": correct_count,
        "total_questions": len(questions),
        "score_percent": attempt.score_percent,
        "review": results,
    }), 201


@learning.get("/api/quizzes")
def quizzes():
    rows = Quiz.query.join(LearningCategory).filter(
        Quiz.published.is_(True), LearningCategory.published.is_(True)
    ).order_by(Quiz.id).all()
    return jsonify([
        {
            "id": quiz.id,
            "title": quiz.title,
            "description": quiz.description,
            "difficulty": quiz.difficulty,
            "passing_score": quiz.passing_score,
            "time_limit_seconds": quiz.time_limit_seconds,
            "category": quiz.category.name,
        }
        for quiz in rows
    ])


@learning.get("/api/quizzes/<int:quiz_id>")
def quiz_detail(quiz_id):
    quiz = Quiz.query.join(LearningCategory).filter(
        Quiz.id == quiz_id,
        Quiz.published.is_(True),
        LearningCategory.published.is_(True),
    ).first_or_404()
    questions = QuizQuestion.query.filter_by(quiz_id=quiz.id).order_by(
        QuizQuestion.position
    ).all()
    if quiz.randomize_questions:
        random.shuffle(questions)
    return jsonify({
        "id": quiz.id,
        "title": quiz.title,
        "description": quiz.description,
        "passing_score": quiz.passing_score,
        "time_limit_seconds": quiz.time_limit_seconds,
        "questions": [_question_json(question) for question in questions],
    })


@learning.post("/api/quizzes/<int:quiz_id>/attempts")
@login_required
def submit_quiz(quiz_id):
    quiz = Quiz.query.join(LearningCategory).filter(
        Quiz.id == quiz_id,
        Quiz.published.is_(True),
        LearningCategory.published.is_(True),
    ).first_or_404()
    payload = request.get_json(silent=True)
    questions = QuizQuestion.query.filter_by(quiz_id=quiz.id).order_by(
        QuizQuestion.position
    ).all()
    if not questions:
        return jsonify({"error": "This quiz has no questions yet."}), 409
    results = _attempt_answers(questions, payload.get("answers") if isinstance(payload, dict) else None)
    if results is None:
        return jsonify({"error": "Answers must map question IDs to answer text."}), 400
    correct_count = sum(answer["correct"] for answer in results)
    score = round(100 * correct_count / len(questions), 1)
    attempt = QuizAttempt(
        user_id=current_user.id,
        quiz_id=quiz.id,
        answers={str(answer["question_id"]): answer["answer"] for answer in results},
        correct_count=correct_count,
        total_questions=len(questions),
        score_percent=score,
        passed=score >= quiz.passing_score,
    )
    db.session.add(attempt)
    db.session.commit()
    return jsonify({
        "attempt_id": attempt.id,
        "correct_count": correct_count,
        "total_questions": len(questions),
        "score_percent": score,
        "passed": attempt.passed,
        "review": results,
    }), 201


@learning.get("/api/quizzes/history")
@login_required
def quiz_history():
    attempts = QuizAttempt.query.filter_by(user_id=current_user.id).order_by(
        QuizAttempt.completed_at.desc()
    ).limit(50).all()
    return jsonify([
        {
            "attempt_id": attempt.id,
            "quiz_id": attempt.quiz_id,
            "score_percent": attempt.score_percent,
            "correct_count": attempt.correct_count,
            "total_questions": attempt.total_questions,
            "passed": attempt.passed,
            "completed_at": attempt.completed_at.isoformat(),
        }
        for attempt in attempts
    ])


@learning.get("/api/announcements")
def announcements():
    rows = Announcement.query.filter_by(published=True).order_by(
        Announcement.created_at.desc()
    ).limit(10).all()
    return jsonify([
        {"id": row.id, "title": row.title, "body": row.body}
        for row in rows
    ])


@learning.get("/api/admin/summary")
@roles_required("admin", "super_admin")
def admin_summary():
    return jsonify({
        "users": User.query.count(),
        "active_users": User.query.filter_by(active=True).count(),
        "admins": User.query.filter(User.role.in_(("admin", "super_admin"))).count(),
        "published_lessons": Lesson.query.filter_by(published=True).count(),
        "exercises": Exercise.query.filter_by(published=True).count(),
        "quizzes": Quiz.query.filter_by(published=True).count(),
        "quiz_attempts": QuizAttempt.query.count(),
        "average_quiz_score": db.session.query(
            func.avg(QuizAttempt.score_percent)
        ).scalar() or 0,
    })


@learning.get("/api/admin/users")
@roles_required("admin", "super_admin")
def admin_users():
    search = request.args.get("search", "").strip()
    query = User.query.order_by(User.created_at.desc())
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(User.full_name.ilike(pattern), User.username.ilike(pattern),
                User.email.ilike(pattern))
        )
    rows = query.limit(200).all()
    return jsonify([
        {
            "id": user.id,
            "full_name": user.full_name,
            "username": user.username,
            "email": user.email,
            "role": user.role,
            "active": user.active,
            "created_at": user.created_at.isoformat(),
        }
        for user in rows
    ])


@learning.put("/api/admin/users/<int:user_id>")
@roles_required("admin", "super_admin")
def update_user(user_id):
    target = db.get_or_404(User, user_id)
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "A JSON user update is required."}), 400
    if target.id == current_user.id:
        return jsonify({"error": "Administrators cannot update their own account here."}), 403
    if current_user.role != "super_admin" and target.role != "user":
        return jsonify({"error": "Only a Super Admin can manage administrator accounts."}), 403
    if set(payload) - {"active", "role"}:
        return jsonify({"error": "Only active status and role can be updated here."}), 400
    if "active" in payload:
        if not isinstance(payload["active"], bool):
            return jsonify({"error": "active must be true or false."}), 400
        target.active = payload["active"]
    if "role" in payload:
        role = payload["role"]
        if current_user.role != "super_admin":
            return jsonify({"error": "Only a Super Admin can change account roles."}), 403
        if role not in {"user", "admin", "super_admin"}:
            return jsonify({"error": "Unknown account role."}), 400
        target.role = role
    _audit("update_user", "user", target.id, payload)
    db.session.commit()
    return jsonify({"id": target.id, "role": target.role, "active": target.active})


@learning.post("/api/admin/lessons")
@roles_required("admin", "super_admin")
def create_lesson():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "A JSON lesson is required."}), 400
    allowed = {
        "category_id", "title", "description", "instructions", "examples",
        "difficulty", "image_url", "video_url", "published",
    }
    if set(payload) - allowed:
        return jsonify({"error": "The lesson contains unsupported fields."}), 400
    category_id = payload.get("category_id")
    if not isinstance(category_id, int) or isinstance(category_id, bool):
        return jsonify({"error": "A valid category_id is required."}), 400
    text_fields = ("title", "description", "instructions")
    if any(not isinstance(payload.get(key), str) for key in text_fields):
        return jsonify({"error": "title, description, and instructions are required."}), 400
    if not payload["title"].strip() or len(payload["title"].strip()) > 160:
        return jsonify({"error": "Lesson title must be between 1 and 160 characters."}), 400
    if any(len(payload[key]) > 10000 for key in ("description", "instructions")):
        return jsonify({"error": "Lesson text fields must be 10,000 characters or fewer."}), 400
    examples = payload.get("examples", "")
    if not isinstance(examples, str) or len(examples) > 10000:
        return jsonify({"error": "examples must be text of at most 10,000 characters."}), 400
    if not all(_valid_media_url(payload.get(key)) for key in ("image_url", "video_url")):
        return jsonify({"error": "Media URLs must be safe HTTP(S) or local guide URLs."}), 400
    if "published" in payload and not isinstance(payload["published"], bool):
        return jsonify({"error": "published must be true or false."}), 400
    category = db.session.get(LearningCategory, category_id)
    if category is None:
        return jsonify({"error": "Learning category not found."}), 404
    difficulty = payload.get("difficulty", "beginner")
    if not isinstance(difficulty, str) or difficulty not in {
        "beginner", "intermediate", "advanced",
    }:
        return jsonify({"error": "Unknown difficulty level."}), 400
    lesson = Lesson(
        category_id=category.id,
        title=payload["title"].strip(),
        description=payload["description"].strip(),
        instructions=payload["instructions"].strip(),
        examples=examples.strip(),
        difficulty=difficulty,
        image_url=payload.get("image_url"),
        video_url=payload.get("video_url"),
        published=payload.get("published", False),
    )
    db.session.add(lesson)
    db.session.flush()
    _audit("create_lesson", "lesson", lesson.id, {"title": lesson.title})
    db.session.commit()
    return jsonify({
        **_lesson_json(lesson),
        "id": lesson.id,
        "category_id": lesson.category_id,
        "published": lesson.published,
    }), 201


@learning.get("/api/admin/categories")
@roles_required("admin", "super_admin")
def admin_categories():
    rows = LearningCategory.query.order_by(LearningCategory.name).all()
    return jsonify([
        {**_category_json(row), "published": row.published}
        for row in rows
    ])


@learning.post("/api/admin/categories")
@roles_required("admin", "super_admin")
def create_category():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) - {"name", "description"}:
        return jsonify({"error": "A category name and optional description are required."}), 400
    name = payload.get("name")
    description = payload.get("description", "")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        return jsonify({"error": "Category name must be between 1 and 80 characters."}), 400
    if not isinstance(description, str) or len(description) > 500:
        return jsonify({"error": "Category description must be at most 500 characters."}), 400
    name = name.strip()
    if LearningCategory.query.filter_by(name=name).first():
        return jsonify({"error": "A category with that name already exists."}), 409
    category = LearningCategory(name=name, description=description.strip())
    db.session.add(category)
    db.session.flush()
    _audit("create_category", "category", category.id, {"name": name})
    db.session.commit()
    return jsonify({**_category_json(category), "published": category.published}), 201


@learning.get("/api/admin/lessons")
@roles_required("admin", "super_admin")
def admin_lessons():
    rows = Lesson.query.order_by(Lesson.id.desc()).limit(500).all()
    return jsonify([
        {
            **_lesson_json(row),
            "category_id": row.category_id,
            "published": row.published,
        }
        for row in rows
    ])


@learning.put("/api/admin/lessons/<int:lesson_id>")
@roles_required("admin", "super_admin")
def update_lesson(lesson_id):
    lesson = db.get_or_404(Lesson, lesson_id)
    payload = request.get_json(silent=True)
    allowed = {
        "category_id", "title", "description", "instructions", "examples",
        "difficulty", "image_url", "video_url", "published",
    }
    if not isinstance(payload, dict) or not payload or set(payload) - allowed:
        return jsonify({"error": "A valid lesson update is required."}), 400
    for key in ("title", "description", "instructions", "examples"):
        if key in payload and not isinstance(payload[key], str):
            return jsonify({"error": f"{key} must be text."}), 400
    if "title" in payload and (
        not payload["title"].strip() or len(payload["title"].strip()) > 160
    ):
        return jsonify({"error": "Lesson title must be between 1 and 160 characters."}), 400
    if any(
        key in payload and len(payload[key]) > 10000
        for key in ("description", "instructions", "examples")
    ):
        return jsonify({"error": "Lesson text fields must be 10,000 characters or fewer."}), 400
    if "category_id" in payload:
        category_id = payload["category_id"]
        if not isinstance(category_id, int) or isinstance(category_id, bool):
            return jsonify({"error": "A valid category_id is required."}), 400
        if db.session.get(LearningCategory, category_id) is None:
            return jsonify({"error": "Learning category not found."}), 404
        lesson.category_id = category_id
    if "difficulty" in payload:
        if not isinstance(payload["difficulty"], str) or payload["difficulty"] not in {
            "beginner", "intermediate", "advanced",
        }:
            return jsonify({"error": "Unknown difficulty level."}), 400
        lesson.difficulty = payload["difficulty"]
    for key in ("image_url", "video_url"):
        if key in payload:
            if not _valid_media_url(payload[key]):
                return jsonify({"error": "Media URLs must be safe HTTP(S) or local guide URLs."}), 400
            setattr(lesson, key, payload[key] or None)
    if "published" in payload:
        if not isinstance(payload["published"], bool):
            return jsonify({"error": "published must be true or false."}), 400
        lesson.published = payload["published"]
    for key in ("title", "description", "instructions", "examples"):
        if key in payload:
            setattr(lesson, key, payload[key].strip())
    _audit("update_lesson", "lesson", lesson.id, payload)
    db.session.commit()
    return jsonify({
        **_lesson_json(lesson),
        "id": lesson.id,
        "category_id": lesson.category_id,
        "published": lesson.published,
    })


def seed_initial_content():
    category = LearningCategory.query.filter_by(
        name="Alphabet and Fingerspelling"
    ).first()
    if category is None:
        category = LearningCategory(
            name="Alphabet and Fingerspelling",
            description="Practice the existing FSL fingerspelling A–Z reference examples.",
        )
        db.session.add(category)
        db.session.flush()

    for letter in ascii_uppercase:
        title = f"FSL fingerspelling: {letter}"
        if Lesson.query.filter_by(title=title).first() is None:
            db.session.add(Lesson(
                category_id=category.id,
                title=title,
                description=f"Study and practice the reference handshape for letter {letter}.",
                difficulty="beginner",
                image_url=f"/static/guide/{letter}.jpg",
                instructions=(
                    "Compare your handshape and palm direction with the reference image. "
                    "Hold your hand fully in frame while practicing."
                ),
                examples=f"Fingerspell the letter {letter}.",
                published=True,
            ))

    quiz = Quiz.query.filter_by(title="FSL Alphabet Recognition").first()
    if quiz is None:
        quiz = Quiz(
            category_id=category.id,
            title="FSL Alphabet Recognition",
            description="Identify letters using the project's FSL alphabet reference images.",
            difficulty="beginner",
            passing_score=70,
            randomize_questions=True,
            published=True,
        )
        db.session.add(quiz)
        db.session.flush()
        for index, letter in enumerate(ascii_uppercase):
            choices = {
                letter,
                ascii_uppercase[(index + 1) % 26],
                ascii_uppercase[(index + 6) % 26],
                ascii_uppercase[(index + 13) % 26],
            }
            db.session.add(QuizQuestion(
                quiz_id=quiz.id,
                prompt="Which FSL fingerspelling letter is shown?",
                options=sorted(choices),
                correct_answer=letter,
                explanation=f"The reference image shows the handshape for {letter}.",
                image_url=f"/static/guide/{letter}.jpg",
                position=index,
            ))

    exercise = Exercise.query.filter_by(title="Practice the FSL Alphabet").first()
    if exercise is None:
        exercise = Exercise(
            category_id=category.id,
            title="Practice the FSL Alphabet",
            description="Identify a letter in a reference image and check your answer.",
            difficulty="beginner",
            published=True,
        )
        db.session.add(exercise)
        db.session.flush()
        for index, letter in enumerate(ascii_uppercase):
            choices = sorted({
                letter,
                ascii_uppercase[(index + 1) % 26],
                ascii_uppercase[(index + 6) % 26],
                ascii_uppercase[(index + 13) % 26],
            })
            db.session.add(ExerciseQuestion(
                exercise_id=exercise.id,
                prompt="Which FSL fingerspelling letter is shown?",
                options=choices,
                correct_answer=letter,
                explanation=f"The reference image shows the handshape for {letter}.",
                image_url=f"/static/guide/{letter}.jpg",
                position=index,
            ))
    db.session.commit()
