/* Progressive enhancement: core form submission and results work without JavaScript. */
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll('input[type="file"]').forEach((input) => {
    input.addEventListener("change", () => {
      const badge = document.querySelector(`[data-file-badge="${input.id}"]`);
      if (badge) {
        if (input.files.length) {
          badge.hidden = false;
          badge.textContent = `Selected: ${input.files[0].name}`;
        } else {
          badge.hidden = true;
          badge.textContent = "";
        }
      }
    });
  });

  const jdTextarea = document.querySelector('textarea[name="job_description_text"]');
  const counter = document.querySelector("[data-char-counter]");
  if (jdTextarea && counter) {
    const maxLen = jdTextarea.getAttribute("maxlength") || "25000";
    const updateCount = () => {
      counter.hidden = false;
      counter.textContent = `${jdTextarea.value.length.toLocaleString()} / ${Number(maxLen).toLocaleString()} chars`;
    };
    jdTextarea.addEventListener("input", updateCount);
    updateCount();
  }

  const assessmentForm = document.querySelector('form[enctype="multipart/form-data"]');
  if (assessmentForm) {
    assessmentForm.addEventListener("submit", () => {
      const submitBtn = assessmentForm.querySelector(".submit-button");
      const statusBox = assessmentForm.querySelector("[data-submit-status]");
      const consent = assessmentForm.querySelector('input[name="llm_extraction_consent"]');
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.setAttribute("aria-busy", "true");
        submitBtn.textContent = "Analyzing documents…";
      }
      if (statusBox) {
        statusBox.hidden = false;
        statusBox.textContent = consent && consent.checked
          ? "Extracting text, running deterministic assessment, and evaluating experimental Gemini shadow comparison…"
          : "Extracting document text and running deterministic skill alignment…";
      }
    });
  }

  const toggleAllBtn = document.querySelector("[data-toggle-all-evidence]");
  if (toggleAllBtn) {
    toggleAllBtn.addEventListener("click", () => {
      const expand = toggleAllBtn.dataset.toggleAllEvidence === "expand";
      document.querySelectorAll("details.skill-disclosure").forEach((el) => {
        el.open = expand;
      });
      toggleAllBtn.dataset.toggleAllEvidence = expand ? "collapse" : "expand";
      toggleAllBtn.textContent = expand ? "Collapse all evidence" : "Expand all evidence";
    });
  }

  const printBtn = document.querySelector("[data-print-report]");
  if (printBtn) {
    printBtn.addEventListener("click", () => {
      document.querySelectorAll("details.skill-disclosure").forEach((el) => {
        el.open = true;
      });
      window.print();
    });
  }
});
