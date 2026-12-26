const knowledgeMap = document.querySelector("[data-knowledge-map]");

if (knowledgeMap) {
  const nodeButtons = [...knowledgeMap.querySelectorAll("[data-node]")];
  const insight = document.querySelector("#map-insight");
  const messages = {
    concept: "A concept can be clear on its own. Select another node to explore how ideas connect.",
    relation: "Relationships link individual concepts. Select a link to review the evidence for it.",
    integration: "Bringing ideas together can take another step, even when each concept makes sense by itself.",
    application: "A familiar idea in a new problem can reveal how it is being applied—not just remembered.",
  };

  nodeButtons.forEach((button) => {
    button.addEventListener("click", () => {
      nodeButtons.forEach((node) => node.setAttribute("aria-pressed", "false"));
      button.setAttribute("aria-pressed", "true");

      if (insight) {
        insight.textContent = messages[button.dataset.node];
      }
    });
  });
}

const stateColors = {
  strong: "#A7DCC2",
  mixed: "#F3D28B",
  limited: "#C6B6D9",
  insufficient: "#D8DBE5",
  unassessed: "#EEF0F4",
};

function addText(parent, tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) {
    element.className = className;
  }
  parent.append(element);
  return element;
}

function renderEvidence(panel, item, illustrative) {
  panel.replaceChildren();
  addText(
    panel,
    "p",
    item.kind === "relationship"
      ? `${item.source_label} → ${item.target_label}`
      : item.kind === "task-link"
        ? `${item.source_label} is included in ${item.target_label}.`
        : item.description,
    "map-evidence-kicker",
  );
  addText(
    panel,
    "h3",
    item.kind === "relationship"
      ? item.relationship_label
      : item.label,
  );
  const status = addText(
    panel,
    "p",
    item.kind === "task-link" ? "Task association" : item.state_label,
    "map-evidence-status",
  );
  status.dataset.state = item.state || "unassessed";
  if (item.kind === "relationship") {
    addText(panel, "p", item.description, "map-evidence-description");
  }
  if (item.kind === "integration" || item.kind === "transfer") {
    const concepts = item.concept_labels?.length
      ? item.concept_labels.join(", ")
      : "No concepts were linked to these tasks.";
    addText(panel, "p", `Concepts in these tasks: ${concepts}`, "map-evidence-description");
  }
  if (item.evidence_summary) {
    addText(panel, "p", item.evidence_summary, "map-evidence-summary");
  }
  if (item.kind === "task-link") {
    addText(
      panel,
      "p",
      "This link marks a concept included in a combined task; it is not a new conceptual relationship.",
      "map-evidence-description",
    );
  }

  if (item.evidence?.length) {
    const list = document.createElement("ul");
    list.className = "map-evidence-list";
    item.evidence.forEach((evidence) => {
      const entry = document.createElement("li");
      addText(
        entry,
        "p",
        `${evidence.phase_label} · ${evidence.outcome}`,
        "map-evidence-outcome",
      );
      addText(entry, "p", evidence.prompt, "map-evidence-prompt");
      const responses = document.createElement("ul");
      evidence.response_lines.forEach((line) => {
        addText(responses, "li", line);
      });
      entry.append(responses);
      list.append(entry);
    });
    panel.append(list);
  } else {
    addText(
      panel,
      "p",
      illustrative
        ? "Illustrative sample only. No real student response is represented."
        : "No task-level response evidence is available for this item.",
      "map-evidence-description",
    );
  }
}

document.querySelectorAll("[data-cytoscape-map]").forEach((container) => {
  const mapDataElement = document.getElementById(container.dataset.mapData);
  const fallback = document.getElementById(`${container.id.replace(/-canvas$/, "")}-fallback`);
  const module = container.closest(".knowledge-map-module");
  const evidencePanel = module?.querySelector(".knowledge-map-evidence");
  if (!mapDataElement || !evidencePanel) {
    return;
  }

  const mapData = JSON.parse(mapDataElement.textContent);
  if (!mapData.available) {
    if (fallback) {
      fallback.textContent = mapData.message;
    }
    return;
  }
  if (typeof window.cytoscape !== "function") {
    if (fallback) {
      fallback.textContent = "The interactive diagram is unavailable. Use the text alternative below.";
    }
    return;
  }

  const conceptNodes = mapData.nodes.filter((node) => node.kind === "concept");
  const challengeNodes = mapData.nodes.filter(
    (node) => node.kind === "integration" || node.kind === "transfer",
  );
  const getPositions = () => {
    const width = container.clientWidth;
    const height = container.clientHeight;
    const compact = width < 520;
    const positions = new Map();
    conceptNodes.forEach((node, index) => {
      const compactPositions = [
        { x: 0.27, y: 0.16 },
        { x: 0.73, y: 0.16 },
        { x: 0.5, y: 0.42 },
      ];
      const position = compact
        ? compactPositions[index] || {
          x: index % 2 === 0 ? 0.27 : 0.73,
          y: 0.16 + Math.floor(index / 2) * 0.2,
        }
        : {
          x: conceptNodes.length === 1
            ? 0.5
            : 0.18 + 0.64 * index / (conceptNodes.length - 1),
          y: 0.25,
        };
      positions.set(node.id, {
        x: width * position.x,
        y: height * position.y,
      });
    });
    challengeNodes.forEach((node, index) => {
      const xFraction = compact
        ? challengeNodes.length === 1 ? 0.5 : index === 0 ? 0.27 : 0.73
        : (index + 1) / (challengeNodes.length + 1);
      positions.set(node.id, {
        x: width * xFraction,
        y: height * (compact ? 0.78 : 0.77),
      });
    });
    return positions;
  };
  const initialPositions = getPositions();

  const cy = window.cytoscape({
    container,
    elements: [
      ...mapData.nodes.map((node) => ({
        data: {
          ...node,
          stateColor: stateColors[node.state] || stateColors.unassessed,
          visualLabel: `${node.label}\n${node.state_label}`,
        },
        position: initialPositions.get(node.id),
      })),
      ...mapData.edges.map((edge) => ({ data: edge })),
    ],
    layout: { name: "preset", fit: true, padding: 26 },
    minZoom: 0.65,
    maxZoom: 1.6,
    userZoomingEnabled: false,
    userPanningEnabled: false,
    boxSelectionEnabled: false,
    style: [
      {
        selector: "node",
        style: {
          label: "data(visualLabel)",
          shape: "round-rectangle",
          width: 108,
          height: 68,
          padding: 5,
          "background-color": "data(stateColor)",
          "background-opacity": 1,
          "border-width": 1.5,
          "border-color": "#273469",
          color: "#1E2749",
          "font-family": "Inter, sans-serif",
          "font-size": 9,
          "font-weight": 600,
          "line-height": 1.3,
          "text-wrap": "wrap",
          "text-max-width": 98,
          "text-valign": "center",
          "text-halign": "center",
          "text-outline-width": 0,
          "text-background-color": "#FAFAFF",
          "text-background-opacity": 0.4,
          "text-background-padding": 2,
          "text-justification": "center",
          "overlay-opacity": 0,
          "z-index": 5,
        },
      },
      {
        selector: "node[state = 'strong']",
        style: { "border-color": "#39745B" },
      },
      {
        selector: "node[state = 'mixed']",
        style: { "border-color": "#9A6D16" },
      },
      {
        selector: "node[state = 'limited']",
        style: { "border-color": "#6E5686", "border-style": "dotted" },
      },
      {
        selector: "node[state = 'insufficient']",
        style: { "border-color": "#72798A", "border-style": "dashed" },
      },
      {
        selector: "node[state = 'unassessed']",
        style: { "border-color": "#A8ACB7", "border-style": "dotted" },
      },
      {
        selector: "node:selected, edge:selected",
        style: {
          "overlay-color": "#273469",
          "overlay-opacity": 0.14,
          "overlay-padding": 6,
        },
      },
      {
        selector: "edge",
        style: {
          width: 2,
          "curve-style": "bezier",
          "control-point-step-size": 26,
          "line-color": "#9AA0B0",
          "target-arrow-shape": "none",
          label: "data(label)",
          color: "#30343F",
          "font-family": "Inter, sans-serif",
          "font-size": 7,
          "font-weight": 600,
          "text-wrap": "wrap",
          "text-max-width": 100,
          "text-rotation": "autorotate",
          "text-background-color": "#FAFAFF",
          "text-background-opacity": 0.94,
          "text-background-padding": 2,
          "text-border-opacity": 0,
          "text-margin-y": -5,
          "overlay-opacity": 0,
          "z-index": 1,
        },
      },
      {
        selector: "edge[kind = 'relationship'][state = 'strong']",
        style: {
          width: 3,
          "line-style": "solid",
          "line-color": "#4D9A78",
        },
      },
      {
        selector: "edge[kind = 'relationship'][state = 'mixed']",
        style: {
          width: 2.5,
          "line-style": "dashed",
          "line-color": "#C08A28",
        },
      },
      {
        selector: "edge[kind = 'relationship'][state = 'limited']",
        style: {
          width: 2,
          "line-style": "dotted",
          "line-color": "#80669B",
        },
      },
      {
        selector: "edge[kind = 'relationship'][state = 'insufficient'], edge[kind = 'relationship'][state = 'unassessed']",
        style: {
          width: 1.5,
          "line-style": "dotted",
          "line-color": "#9DA2AF",
        },
      },
      {
        selector: "edge[kind = 'task-link']",
        style: {
          width: 1,
          "line-style": "dashed",
          "line-color": "#AEB2BF",
          color: "#747B8B",
          "font-size": 6,
          opacity: 0.72,
          "z-index": 0,
        },
      },
    ],
  });

  if (fallback) {
    fallback.hidden = true;
  }

  const mapItems = new Map(
    [...mapData.nodes, ...mapData.edges].map((item) => [item.id, item]),
  );
  const selectMapItem = (id) => {
    const item = mapItems.get(id);
    const element = cy.getElementById(id);
    if (!item || element.empty()) {
      return;
    }
    cy.elements().unselect();
    element.select();
    renderEvidence(evidencePanel, item, mapData.illustrative);
    module.querySelectorAll("[data-map-select]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.mapSelect === id));
    });
  };

  cy.on("tap", "node, edge", (event) => {
    selectMapItem(event.target.id());
  });
  module.querySelectorAll("[data-map-select]").forEach((button) => {
    button.addEventListener("click", () => {
      selectMapItem(button.dataset.mapSelect);
    });
  });

  if (typeof ResizeObserver === "function") {
    new ResizeObserver(() => {
      const positions = getPositions();
      cy.batch(() => {
        cy.nodes().forEach((node) => {
          const position = positions.get(node.id());
          if (position) {
            node.position(position);
          }
        });
      });
      cy.resize();
      cy.fit(undefined, 26);
    }).observe(container);
  } else {
    window.addEventListener("resize", () => {
      const positions = getPositions();
      cy.batch(() => {
        cy.nodes().forEach((node) => {
          const position = positions.get(node.id());
          if (position) {
            node.position(position);
          }
        });
      });
      cy.resize();
      cy.fit(undefined, 26);
    });
  }
});
