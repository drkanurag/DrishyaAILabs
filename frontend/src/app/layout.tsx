import type { Metadata } from "next";
import { AppShell } from "@/components/layout/AppShell";
import { AuthSiteProvider } from "@/context/AuthSiteContext";
import "./globals.css";

export const metadata: Metadata = {
  title: "Drishya Plant Intelligence | Drishya AI Labs",
  description: "Intelligent industrial operations, Digital Twin, and predictive alarm management platform.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body>
        <AuthSiteProvider>
          <AppShell>{children}</AppShell>
        </AuthSiteProvider>
      </body>
    </html>
  );
}
