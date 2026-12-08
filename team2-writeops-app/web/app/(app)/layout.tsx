// Every page in the (app) folder needs a signed-in user.
// The folder name in brackets is a "route group": it does not appear in the URL
// (app/(app)/dashboard/page.tsx is served at /dashboard).

import { AppShell } from "@/components/app-shell";
import { AuthProvider } from "@/lib/auth";

export default function SignedInLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthProvider>
      <AppShell>{children}</AppShell>
    </AuthProvider>
  );
}
