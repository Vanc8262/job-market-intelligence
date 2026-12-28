import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// jsdom does not scroll. Some test files run without it.
if (typeof window !== "undefined") window.scrollTo = () => {};

afterEach(cleanup);
