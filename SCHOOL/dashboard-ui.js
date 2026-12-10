"use strict";

// Small presentation helpers shared by Daily Trips and Master Schedule.
const DashboardUI = (() => {
  const statusKinds = ["pending", "complete", "void"];

  function element(tag, value, className) {
    const node = document.createElement(tag);
    if (value !== undefined) node.textContent = value;
    if (className) node.className = className;
    return node;
  }

  function icon(name, className = "") {
    const namespace = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(namespace, "svg");
    const symbol = document.createElementNS(namespace, "use");
    svg.setAttribute("class", `icon ${className}`.trim());
    svg.setAttribute("aria-hidden", "true");
    symbol.setAttribute("href", `#icon-${name}`);
    svg.append(symbol);
    return svg;
  }

  function detailItem(label, value, className = "") {
    const item = element("div", undefined, className);
    item.append(element("dt", label), element("dd", value === "" ? "—" : value));
    return item;
  }

  function statusKind(text) {
    const normalized = text.trim().toLowerCase();
    return statusKinds.includes(normalized) ? normalized : "";
  }

  function statusPill(status) {
    const kind = statusKind(status);
    return element("span", status.trim() ? status : "No status", kind ? `status-pill status-${kind}` : "status-pill");
  }

  return { element, icon, detailItem, statusKinds, statusKind, statusPill };
})();
