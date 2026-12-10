import React from "react";
import { AlertTriangle, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";

interface Props {
  children: React.ReactNode;
}

interface State {
  hasError: boolean;
  error: Error | null;
}

export class RouteErrorBoundary extends React.Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error };
  }

  override componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error("RouteErrorBoundary caught error:", error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-[60vh] items-center justify-center p-6">
          <div className="max-w-md rounded-lg border border-subtle bg-panel p-6 text-center shadow-sm">
            <AlertTriangle className="mx-auto mb-3 h-7 w-7 text-status-error" />
            <h2 className="text-base font-semibold text-ink-primary">Something went wrong</h2>
            <p className="mt-1.5 text-xs text-ink-secondary">
              {this.state.error?.message || "An unexpected UI error occurred while rendering this view."}
            </p>
            <div className="mt-4 flex justify-center gap-2">
              <Button
                size="sm"
                variant="outline"
                onClick={() => this.setState({ hasError: false, error: null })}
              >
                <RotateCcw className="mr-1.5 h-3.5 w-3.5" />
                Try again
              </Button>
              <Button size="sm" onClick={() => window.location.assign("/app/dashboard")}>
                Go to Dashboard
              </Button>
            </div>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
