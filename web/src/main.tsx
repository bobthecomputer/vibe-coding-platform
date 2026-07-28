import React from "react";
import { createRoot } from "react-dom/client";

import "./fluxio/styles.css";
import "./fluxio/neyviaProductMode.css";
import "./fluxio/neyviaChips.css";
import "./fluxio/neyviaRoleRoute.css";
import "./fluxio/neyviaDividers.css";
import { FluxioApp } from "./fluxio/FluxioApp";
import { registerFluxioPwa } from "./pwa";

const rootElement = document.getElementById("root");

if (!rootElement) {
  throw new Error("Neyvia web root element is missing.");
}

createRoot(rootElement).render(
  <React.StrictMode>
    <FluxioApp />
  </React.StrictMode>,
);

void registerFluxioPwa();
