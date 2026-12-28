import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-sans/700.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "./theme.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { HashRouter } from "react-router";
import { App } from "./App";
import { SnapshotProvider } from "./snapshotContext";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <HashRouter>
      <SnapshotProvider>
        <App />
      </SnapshotProvider>
    </HashRouter>
  </StrictMode>,
);
