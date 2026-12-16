const statusLabels = {
  PASSED: "Успешно",
  FAILED: "Не прошло",
  PENDING: "Ожидает проверки",
};
const submitForm = document.querySelector("#submit-form");
const submitResult = document.querySelector("#submit-result");
const reportsForm = document.querySelector("#reports-form");
const reportsMessage = document.querySelector("#reports-message");
const reportsResult = document.querySelector("#reports-result");

function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function api(path, options) {
  const response = await fetch(path, options);
  const body = await response.json();
  if (!response.ok) {
    const error = new Error(body.error.message);
    error.submissionId = body.error.submission_id;
    throw error;
  }
  return body;
}

function reportCard(submission, status, report) {
  const card = document.createElement("article");
  const heading = document.createElement("p");
  heading.append(element("strong", submission.student + " · " + submission.filename + " "),
    element("span", statusLabels[status], "badge " + status.toLowerCase()));
  const time = new Date(submission.submitted_at).toLocaleString("ru-RU");
  const meta = element("small", time + " · " + submission.size_bytes + " Б · " + submission.submission_id);
  card.append(heading, meta);
  if (report) {
    const details = document.createElement("details");
    details.append(element("summary", "Детали проверки"), element("p", report.details));
    card.append(details);
  } else {
    card.append(retryButton(submission.submission_id, async () => {
      await loadReports(submission.assignment_id);
    }));
  }
  return card;
}

function retryButton(submissionId, onSuccess) {
  const controls = document.createElement("p");
  const button = element("button", "Повторить анализ");
  button.type = "button";
  const message = element("span", "");
  message.setAttribute("role", "status");
  controls.append(button, message);
  button.addEventListener("click", async () => {
    button.disabled = true;
    message.textContent = "";
    try {
      const report = await api("/submissions/" + submissionId + "/analysis", { method: "POST" });
      await onSuccess(report);
    } catch (error) {
      message.textContent = " " + error.message;
    } finally {
      button.disabled = false;
    }
  });
  return controls;
}

async function loadReports(assignmentId) {
  const button = reportsForm.querySelector("button");
  button.disabled = true;
  reportsMessage.className = "";
  reportsMessage.textContent = "Загружаем отчёты…";
  reportsResult.replaceChildren();
  try {
    const data = await api("/assignments/" + encodeURIComponent(assignmentId) + "/reports");
    reportsMessage.textContent = data.total
      ? "Всего " + data.total + " · Успешно " + data.counts.PASSED +
        " · Не прошло " + data.counts.FAILED + " · Ожидают " + data.counts.PENDING
      : "По этому заданию пока нет сдач.";
    reportsResult.replaceChildren(...data.items.map(
      ({ submission, status, report }) => reportCard(submission, status, report)));
  } catch (error) {
    reportsMessage.className = "error";
    reportsMessage.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

reportsForm.addEventListener("submit", (event) => {
  event.preventDefault();
  loadReports(reportsForm.elements.assignment_id.value.trim());
});

submitForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = submitForm.querySelector("button");
  button.disabled = true;
  submitResult.textContent = "Сохраняем и проверяем файл…";
  try {
    const { submission, report } = await api("/submissions", {
      method: "POST",
      body: new FormData(submitForm),
    });
    submitResult.replaceChildren(reportCard(submission, report.status, report));
    reportsForm.elements.assignment_id.value = submission.assignment_id;
    await loadReports(submission.assignment_id);
  } catch (error) {
    submitResult.replaceChildren(element("p", error.message, "error"));
    if (error.submissionId) {
      submitResult.append(element("p", error.submissionId),
        retryButton(error.submissionId, async (report) => {
          const submission = await api("/submissions/" + report.submission_id);
          submitResult.replaceChildren(reportCard(submission, report.status, report));
          reportsForm.elements.assignment_id.value = submission.assignment_id;
          await loadReports(submission.assignment_id);
        }));
    }
  } finally {
    button.disabled = false;
  }
});
