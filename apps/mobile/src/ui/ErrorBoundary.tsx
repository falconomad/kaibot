// One broken part never takes the page down (the web's components/ErrorBoundary.tsx): the rest, the header, the halt bar
// and the tabs stay. Every page has one (Screen), and so do Home's independent parts.
import { router } from "expo-router";
import { Component, Fragment, type ReactNode } from "react";
import { View } from "react-native";
import { Button } from "./Button";
import { Card } from "./Card";
import { T } from "./Text";

interface Props { /** what it holds, for the log */ name: string; children: ReactNode; /** its own stand-in: Safety keeps "Pause buying" in reach */ fallback?: (retry: () => void) => ReactNode }
export class ErrorBoundary extends Component<Props, { error: unknown; attempt: number }> {
  state = { error: null as unknown, attempt: 0 };
  static getDerivedStateFromError(error: unknown) { return { error: error ?? new Error("render error") }; }
  componentDidCatch(error: unknown) { console.error(`[boundary] ${this.props.name} failed to render:`, error); }
  retry = () => this.setState((s) => ({ error: null, attempt: s.attempt + 1 }));
  render() {
    if (this.state.error === null) return <Fragment key={this.state.attempt}>{this.props.children}</Fragment>;
    if (this.props.fallback) return this.props.fallback(this.retry);
    return (
      <Card>
        <View accessibilityRole="alert"><T weight="600">{"This part couldn't load."}</T><T size="sm" tone="text2">Try again, or open Safety. Nothing in the engine changed.</T></View>
        <Button small label="Try again" onPress={this.retry} /><Button kind="link" label="Safety" onPress={() => router.navigate("/safety")} />
      </Card>
    );
  }
}
