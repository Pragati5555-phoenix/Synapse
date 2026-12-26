const menuToggle = document.querySelector(".menu-toggle");
const primaryNavigation = document.querySelector("#primary-navigation");

if (menuToggle && primaryNavigation) {
  const closeMenu = () => {
    menuToggle.setAttribute("aria-expanded", "false");
    primaryNavigation.classList.remove("is-open");
  };

  menuToggle.addEventListener("click", () => {
    const isExpanded = menuToggle.getAttribute("aria-expanded") === "true";
    menuToggle.setAttribute("aria-expanded", String(!isExpanded));
    primaryNavigation.classList.toggle("is-open", !isExpanded);
  });

  primaryNavigation.addEventListener("click", (event) => {
    if (event.target instanceof HTMLAnchorElement) {
      closeMenu();
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && menuToggle.getAttribute("aria-expanded") === "true") {
      closeMenu();
      menuToggle.focus();
    }
  });
}

const focusOnLoad = document.querySelector("[data-focus-on-load]");
if (focusOnLoad instanceof HTMLElement) {
  focusOnLoad.focus();
}

const assessmentProgress = document.querySelector("[data-assessment-progress]");
if (assessmentProgress instanceof HTMLElement) {
  const phases = [...document.querySelectorAll(".phase-section")];
  const phaseLinks = [...document.querySelectorAll("[data-phase-link]")];
  const progressLabel = assessmentProgress.querySelector("[data-progress-label]");
  const progressBar = assessmentProgress.querySelector('[role="progressbar"]');
  const progressFill = assessmentProgress.querySelector("[data-progress-fill]");

  const setCurrentPhase = (phase) => {
    const index = phases.indexOf(phase);
    if (index < 0) return;

    const phaseName = phase.querySelector("h2")?.textContent?.trim() ?? "";
    const label = `Phase ${index + 1} of ${phases.length}: ${phaseName}`;
    phaseLinks.forEach((link) => {
      if (link.getAttribute("href") === `#${phase.id}`) {
        link.setAttribute("aria-current", "step");
      } else {
        link.removeAttribute("aria-current");
      }
    });
    if (progressLabel) progressLabel.textContent = label;
    if (progressBar) {
      progressBar.setAttribute("aria-valuenow", String(index + 1));
      progressBar.setAttribute("aria-valuetext", label);
    }
    if (progressFill) {
      progressFill.style.width = `${((index + 1) / phases.length) * 100}%`;
    }
  };

  if (phases.length > 0) {
    assessmentProgress.hidden = false;
    phaseLinks.forEach((link) => {
      link.addEventListener("click", () => {
        const phase = document.getElementById(link.hash.slice(1));
        if (phase) setCurrentPhase(phase);
      });
    });

    if ("IntersectionObserver" in window) {
      const observer = new IntersectionObserver(
        (entries) => {
          const visiblePhase = entries
            .filter((entry) => entry.isIntersecting)
            .sort((first, second) => first.boundingClientRect.top - second.boundingClientRect.top)[0];
          if (visiblePhase?.target instanceof HTMLElement) {
            setCurrentPhase(visiblePhase.target);
          }
        },
        { rootMargin: "-18% 0px -68% 0px", threshold: 0 },
      );
      phases.forEach((phase) => observer.observe(phase));
    }
  }
}

const updateSelection = (field) => {
  if (field instanceof HTMLInputElement && /^(checkbox|radio)$/.test(field.type)) {
    document.querySelectorAll(".choice-option").forEach((option) => {
      const input = option.querySelector("input");
      option.classList.toggle(
        "is-selected",
        input instanceof HTMLInputElement && input.checked,
      );
    });
  } else if (field instanceof HTMLSelectElement) {
    field.parentElement?.classList.toggle("is-selected", field.value !== "");
  }
};

document.querySelectorAll(".choice-option input, select.response-input").forEach((field) => {
  updateSelection(field);
  field.addEventListener("change", () => updateSelection(field));
});

document.querySelectorAll("form").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (form.dataset.submitting === "true") {
      event.preventDefault();
      return;
    }

    const submitter = event.submitter;
    if (!(submitter instanceof HTMLButtonElement)) return;

    form.dataset.submitting = "true";
    form.setAttribute("aria-busy", "true");
    submitter.classList.add("is-loading");
    submitter.setAttribute("aria-disabled", "true");
    const loadingLabel = submitter.dataset.loadingLabel || "Saving your response...";
    submitter.replaceChildren(document.createTextNode(loadingLabel));

    const status = document.createElement("span");
    status.className = "sr-only";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    status.textContent = loadingLabel;
    form.append(status);
  });
});
