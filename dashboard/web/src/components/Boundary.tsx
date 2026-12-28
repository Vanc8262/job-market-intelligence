import { Component, type ReactNode } from "react";

/** Keeps one failure to one panel. */
export class Boundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  override render() {
    if (this.state.failed) {
      return (
        <p role="alert" className="failed-panel">
          This part of the page could not be shown.
        </p>
      );
    }
    return this.props.children;
  }
}
