const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
const notice = document.getElementById("platform-notice");

async function api(url, options = {}) {
  const headers = new Headers(options.headers || {});
  headers.set("X-CSRFToken", csrfToken);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(url, { ...options, headers });
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error(`The server returned an invalid response (HTTP ${response.status}).`);
  }
  if (!response.ok) throw new Error(payload.error || `Request failed (${response.status}).`);
  return payload;
}

function showNotice(message, success = false) {
  notice.textContent = message;
  notice.classList.toggle("success", success);
  notice.hidden = !message;
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function statCard(label, value) {
  const card = element("article", "card stat-card");
  card.append(element("span", "field-label", label), element("strong", "", value));
  return card;
}

function renderStats(target, stats) {
  target.replaceChildren(
    statCard("LESSONS COMPLETED", stats.lessons_completed),
    statCard("EXERCISES COMPLETED", stats.exercises_completed),
    statCard("QUIZZES TAKEN", stats.quizzes_taken),
    statCard("AVERAGE QUIZ SCORE", `${stats.average_quiz_score}%`),
  );
}

function lessonCard(lesson, signedIn) {
  const card = element("article", "card learning-card");
  if (lesson.image_url) {
    const image = element("img", "learning-image");
    image.src = lesson.image_url;
    image.alt = `FSL example for ${lesson.title}`;
    card.append(image);
  }
  card.append(
    element("p", "eyebrow", lesson.category),
    element("h3", "", lesson.title),
    element("p", "learning-description", lesson.description),
    element("p", "learning-instructions", lesson.instructions),
  );
  const button = element(
    "button",
    lesson.completed ? "button button-secondary" : "button button-primary",
    lesson.completed ? "Completed" : signedIn ? "Mark complete" : "Sign in to save",
  );
  button.type = "button";
  button.disabled = lesson.completed || !signedIn;
  if (signedIn && !lesson.completed) {
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await api(`/api/learning/lessons/${lesson.id}/complete`, { method: "POST" });
        showNotice("Lesson completed and saved to your progress.", true);
        await loadLessons(signedIn);
        await loadProgress();
      } catch (error) {
        button.disabled = false;
        showNotice(error.message);
      }
    });
  }
  card.append(button);
  return card;
}

async function loadLessons(signedIn) {
  const lessons = await api("/api/learning/lessons");
  const target = document.getElementById("lesson-list");
  target.replaceChildren(...lessons.map((lesson) => lessonCard(lesson, signedIn)));
  if (!lessons.length) target.append(element("p", "empty-copy", "No published lessons are available."));
}

function assessmentListCard(item, kind, signedIn) {
  const card = element("article", "card learning-card");
  card.append(
    element("p", "eyebrow", item.category || item.difficulty),
    element("h3", "", item.title),
    element("p", "learning-description", item.description),
  );
  const button = element(
    "button",
    "button button-primary",
    signedIn ? `Start ${kind}` : "Sign in to save results",
  );
  button.type = "button";
  button.disabled = !signedIn;
  if (signedIn) {
    button.addEventListener("click", () => openAssessment(kind, item.id));
  }
  card.append(button);
  return card;
}

async function loadAssessmentLists(signedIn) {
  const [exercises, quizzes] = await Promise.all([
    api("/api/exercises"),
    api("/api/quizzes"),
  ]);
  document.getElementById("exercise-list").replaceChildren(
    ...exercises.map((item) => assessmentListCard(item, "exercise", signedIn)),
  );
  document.getElementById("quiz-list").replaceChildren(
    ...quizzes.map((item) => assessmentListCard(item, "quiz", signedIn)),
  );
}

function questionNode(question, index) {
  const fieldset = element("fieldset", "question-card");
  fieldset.dataset.questionId = question.id;
  fieldset.append(element("legend", "", `${index + 1}. ${question.prompt}`));
  if (question.image_url) {
    const image = element("img", "question-image");
    image.src = question.image_url;
    image.alt = "FSL alphabet reference";
    fieldset.append(image);
  }
  const choices = element("div", "question-options");
  for (const [optionIndex, option] of question.options.entries()) {
    const label = element("label", "question-option");
    const input = document.createElement("input");
    input.type = "radio";
    input.name = `question-${question.id}`;
    input.value = option;
    input.required = true;
    label.append(input, document.createTextNode(option));
    choices.append(label);
  }
  fieldset.append(choices);
  return fieldset;
}

async function openAssessment(kind, id) {
  const section = document.getElementById("assessment");
  const content = document.getElementById("assessment-content");
  const base = kind === "quiz" ? `/api/quizzes/${id}` : `/api/exercises/${id}`;
  try {
    const assessment = await api(base);
    content.replaceChildren();
    content.append(
      element("p", "eyebrow", kind === "quiz" ? "QUIZ" : "EXERCISE"),
      element("h2", "", assessment.title),
      element("p", "learning-description", assessment.description),
    );
    const form = document.createElement("form");
    form.className = "assessment-form";
    assessment.questions.forEach((question, index) => {
      form.append(questionNode(question, index));
    });
    const submit = element("button", "button button-primary", "Submit answers");
    submit.type = "submit";
    form.append(submit);
    const result = element("div", "assessment-result");
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      submit.disabled = true;
      const answers = {};
      for (const fieldset of form.querySelectorAll("fieldset[data-question-id]")) {
        const checked = fieldset.querySelector("input:checked");
        if (checked) answers[fieldset.dataset.questionId] = checked.value;
      }
      try {
        const response = await api(`${base}/attempts`, {
          method: "POST",
          body: JSON.stringify({ answers }),
        });
        result.replaceChildren(
          element(
            "h3",
            "",
            `${response.score_percent}% · ${response.correct_count}/${response.total_questions} correct`,
          ),
          element("p", "learning-description", response.passed === undefined
            ? "Exercise result saved."
            : response.passed ? "Passed." : "Not passed yet; you can retake this quiz."),
        );
        for (const answer of response.review) {
          result.append(element(
            "p",
            answer.correct ? "review-correct" : "review-incorrect",
            `${answer.correct ? "Correct" : `Correct answer: ${answer.correct_answer}`}. ${answer.explanation}`,
          ));
        }
        submit.textContent = "Completed";
        showNotice("Your result has been saved.", true);
        await loadProgress();
        await loadHistory();
      } catch (error) {
        submit.disabled = false;
        showNotice(error.message);
      }
    });
    content.append(form, result);
    section.hidden = false;
    section.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    showNotice(error.message);
  }
}

async function loadProgress() {
  try {
    renderStats(
      document.getElementById("progress-cards"),
      await api("/api/learning/progress"),
    );
  } catch (error) {
    document.getElementById("progress-cards").replaceChildren(
      element(
        "p",
        "empty-copy",
        currentUser
          ? `Could not load your progress: ${error.message}`
          : "Sign in to save and view your learning progress.",
      ),
    );
    if (currentUser) showNotice(error.message);
  }
}

async function loadHistory() {
  try {
    const history = await api("/api/quizzes/history");
    const target = document.getElementById("quiz-history");
    target.replaceChildren(element("h3", "", "Recent quiz attempts"));
    if (!history.length) {
      target.append(element("p", "empty-copy", "No quiz attempts yet."));
      return;
    }
    for (const attempt of history) {
      target.append(element(
        "p",
        "history-row",
        `Quiz #${attempt.quiz_id} · ${attempt.score_percent}% · ${attempt.passed ? "Passed" : "Not passed"} · ${new Date(attempt.completed_at).toLocaleString()}`,
      ));
    }
  } catch (error) {
    const target = document.getElementById("quiz-history");
    target.replaceChildren();
    if (currentUser) {
      target.append(element("p", "empty-copy", `Could not load quiz history: ${error.message}`));
      showNotice(error.message);
    }
  }
}

async function loadAdmin() {
  try {
    const summary = await api("/api/admin/summary");
    document.getElementById("admin-summary").replaceChildren(
      statCard("REGISTERED USERS", summary.users),
      statCard("ACTIVE USERS", summary.active_users),
      statCard("ADMINISTRATORS", summary.admins),
      statCard("PUBLISHED LESSONS", summary.published_lessons),
      statCard("EXERCISES", summary.exercises),
      statCard("QUIZZES", summary.quizzes),
      statCard("QUIZ ATTEMPTS", summary.quiz_attempts),
      statCard("AVERAGE SCORE", `${Number(summary.average_quiz_score).toFixed(1)}%`),
    );
    const users = await api("/api/admin/users");
    const container = document.getElementById("admin-users");
    container.replaceChildren();
    for (const user of users) {
      const row = element("article", "admin-user-row");
      row.append(
        element("strong", "", user.full_name),
        element("span", "", `@${user.username} · ${user.email}`),
        element("span", "", `${user.role.replace("_", " ")} · ${user.active ? "Active" : "Inactive"}`),
      );
      const canManage = user.id !== currentUser.id
        && (currentUser.role === "super_admin" || user.role === "user");
      if (canManage) {
        const button = element("button", "button button-secondary", user.active ? "Deactivate" : "Activate");
        button.type = "button";
        button.addEventListener("click", async () => {
          try {
            await api(`/api/admin/users/${user.id}`, {
              method: "PUT",
              body: JSON.stringify({ active: !user.active }),
            });
            await loadAdmin();
          } catch (error) {
            showNotice(error.message);
          }
        });
        row.append(button);
      }
      if (currentUser.role === "super_admin" && user.id !== currentUser.id) {
        const role = document.createElement("select");
        role.setAttribute("aria-label", `Role for ${user.username}`);
        for (const value of ["user", "admin", "super_admin"]) {
          const option = element("option", "", value.replace("_", " "));
          option.value = value;
          option.selected = value === user.role;
          role.append(option);
        }
        role.addEventListener("change", async () => {
          try {
            await api(`/api/admin/users/${user.id}`, {
              method: "PUT",
              body: JSON.stringify({ role: role.value }),
            });
            await loadAdmin();
          } catch (error) {
            showNotice(error.message);
          }
        });
        row.append(role);
      }
      container.append(row);
    }
    await loadAdminContent();
  } catch (error) {
    showNotice(error.message);
  }
}

async function loadAdminContent() {
  const [categories, lessons] = await Promise.all([
    api("/api/admin/categories"),
    api("/api/admin/lessons"),
  ]);
  const categorySelect = document.querySelector("#admin-lesson-form [name=category_id]");
  categorySelect.replaceChildren(...categories.map((category) => {
    const option = element("option", "", category.name);
    option.value = category.id;
    return option;
  }));
  const target = document.getElementById("admin-lessons");
  target.replaceChildren();
  for (const lesson of lessons) {
    const row = element("article", "admin-user-row");
    row.append(
      element("strong", "", lesson.title),
      element("span", "", `${lesson.category} · ${lesson.published ? "Published" : "Draft"}`),
    );
    const toggle = element(
      "button",
      "button button-secondary",
      lesson.published ? "Unpublish" : "Publish",
    );
    toggle.type = "button";
    toggle.addEventListener("click", async () => {
      try {
        await api(`/api/admin/lessons/${lesson.id}`, {
          method: "PUT",
          body: JSON.stringify({ published: !lesson.published }),
        });
        await loadAdminContent();
      } catch (error) {
        showNotice(error.message);
      }
    });
    row.append(toggle);
    target.append(row);
  }
}

function bindAdminForms() {
  document.getElementById("admin-category-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      await api("/api/admin/categories", {
        method: "POST",
        body: JSON.stringify({
          name: data.get("name"),
          description: data.get("description"),
        }),
      });
      form.reset();
      showNotice("Category created.", true);
      await loadAdminContent();
    } catch (error) {
      showNotice(error.message);
    }
  });
  document.getElementById("admin-lesson-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      await api("/api/admin/lessons", {
        method: "POST",
        body: JSON.stringify({
          category_id: Number(data.get("category_id")),
          title: data.get("title"),
          description: data.get("description"),
          instructions: data.get("instructions"),
          examples: data.get("examples"),
          image_url: data.get("image_url"),
          video_url: data.get("video_url"),
          difficulty: data.get("difficulty"),
          published: data.has("published"),
        }),
      });
      form.reset();
      showNotice("Lesson created.", true);
      await loadAdminContent();
      await loadLessons(Boolean(currentUser));
    } catch (error) {
      showNotice(error.message);
    }
  });
}

let currentUser = null;
async function initialize() {
  try {
    const identity = await api("/api/platform/me");
    currentUser = identity.authenticated ? identity : null;
    if (currentUser) {
      document.getElementById("welcome-heading").textContent = `Welcome, ${currentUser.full_name}.`;
      const account = document.getElementById("platform-account");
      account.href = "/profile";
      account.textContent = "My profile";
      document.getElementById("account-prompt").hidden = true;
    }
    await Promise.all([
      loadLessons(Boolean(currentUser)),
      loadAssessmentLists(Boolean(currentUser)),
      loadProgress(),
      loadHistory(),
    ]);
    if (currentUser && ["admin", "super_admin"].includes(currentUser.role)) {
      document.getElementById("admin-panel").hidden = false;
      document.getElementById("admin-panel").scrollIntoView({ behavior: "smooth", block: "nearest" });
      bindAdminForms();
      await loadAdmin();
    }
  } catch (error) {
    showNotice(error.message);
  }
}

initialize();
