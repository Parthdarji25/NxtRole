import "@testing-library/jest-dom/vitest";

import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";

// A busy computer, or measuring coverage, draws screens several times slower.
configure({ asyncUtilTimeout: 5_000 });

// Remove rendered components between tests.
afterEach(() => {
  cleanup();
});
