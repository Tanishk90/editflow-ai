import type { Metadata } from "next";
import "./globals.css";
import { AuthProvider } from "@/components/AuthProvider";
import { BackendStatusBanner } from "@/components/BackendStatusBanner";
import { Navbar } from "@/components/Navbar";

export const metadata: Metadata = {
  title: "EditFlow AI — Natural Language Video Editing SaaS",
  description:
    "Upload videos up to 20 minutes, describe edits in plain language, review a structured editing plan, and export with FFmpeg.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-[#07070b] text-zinc-100 antialiased">
        <AuthProvider>
          <Navbar />
          <BackendStatusBanner />
          <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6">{children}</main>
        </AuthProvider>
      </body>
    </html>
  );
}
