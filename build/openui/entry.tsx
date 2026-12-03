// PRISM's interactive-answer bundle: open-intelligent-ui's component library (MIT) with the
// OpenUI renderer, exposed as window.__PrismOpenUI for web/js/chat/openui.js.
import React from "react";
import { createRoot } from "react-dom/client";
import { Renderer } from "@openuidev/react-lang";
import { library } from "./upstream/src/lib/library";
import { runLibraryAction } from "./upstream/src/lib/actions";

(window as unknown as Record<string, unknown>).__PrismOpenUI = { React, createRoot, Renderer, library, runLibraryAction };
