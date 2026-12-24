import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./app/App";
import { createSampleProvider } from "./data/mock/provider";
import "../style.css";

const provider = createSampleProvider();
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {/* The URL controls the search input, so each keystroke must commit synchronously. */}
    <BrowserRouter useTransitions={false}>
      <App provider={provider} />
    </BrowserRouter>
  </StrictMode>,
);
