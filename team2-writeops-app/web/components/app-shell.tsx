"use client";

// The frame around every page after login:
//   left   sidebar: logo, menu, the user + sign out   (top bar on small screens)
//   right  the page

import { FileText, LogOut, UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { Avatar, Logo } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { ROLES, initials } from "@/lib/roles";

const NAV = [
  { href: "/dashboard", label: "Articles", icon: FileText },
  { href: "/profile", label: "Profile", icon: UserRound },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[240px_minmax(0,1fr)]">
      <Sidebar />
      <main className="min-w-0 px-5 py-8 lg:px-10">{children}</main>
    </div>
  );
}

function Sidebar() {
  const pathname = usePathname();
  return (
    <aside className="flex items-center gap-4 border-b border-line bg-surface px-5 py-3 lg:sticky lg:top-0 lg:h-dvh lg:flex-col lg:items-stretch lg:gap-0 lg:border-b-0 lg:border-r lg:px-3 lg:py-5">
      <Link href="/dashboard" className="px-2 lg:mb-8">
        <Logo />
      </Link>
      <nav aria-label="Main" className="flex gap-1 lg:flex-col">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = pathname === href || pathname.startsWith(href + "/");
          return (
            <Link key={href} href={href} aria-current={active ? "page" : undefined}
                  className={`flex items-center gap-2.5 rounded-[var(--radius-ui)] px-2.5 py-2 text-sm transition-colors ${
                    active ? "bg-subtle font-medium text-ink" : "text-ink-2 hover:bg-subtle hover:text-ink"
                  }`}>
              <Icon className="h-4 w-4" aria-hidden />
              <span className="hidden sm:inline">{label}</span>
            </Link>
          );
        })}
      </nav>
      <UserBox />
    </aside>
  );
}

/** Bottom of the sidebar: who is signed in, and the sign-out button. */
function UserBox() {
  const { user, signOut } = useAuth();
  const [busy, setBusy] = useState(false);
  return (
    <div className="ml-auto flex items-center gap-2.5 lg:ml-0 lg:mt-auto lg:border-t lg:border-line lg:px-2 lg:pt-4">
      <Link href="/profile" className="flex min-w-0 items-center gap-2.5" title="Your profile">
        <Avatar text={initials(user.full_name)} />
        <span className="hidden min-w-0 lg:block">
          <span className="block truncate text-sm font-medium text-ink">{user.full_name}</span>
          <span className="block truncate text-xs text-ink-3">{ROLES[user.role].label}</span>
        </span>
      </Link>
      <button type="button" aria-label="Sign out" title="Sign out" disabled={busy}
              onClick={() => { setBusy(true); signOut(); }}
              className="ml-auto rounded-[var(--radius-ui)] p-2 text-ink-3 hover:bg-subtle hover:text-ink">
        <LogOut className="h-4 w-4" aria-hidden />
      </button>
    </div>
  );
}

/** Page title row, same on every page. */
export function PageHeader({ kicker, title, description, actions }: {
  kicker?: string; title: string; description?: string; actions?: React.ReactNode;
}) {
  return (
    <header className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div>
        {kicker && <p className="mb-1.5 text-xs font-medium uppercase tracking-wider text-ink-3">{kicker}</p>}
        <h1 className="font-serif text-[32px] font-semibold leading-tight tracking-[-0.01em]">{title}</h1>
        {description && <p className="mt-1.5 text-sm text-ink-2">{description}</p>}
      </div>
      {actions}
    </header>
  );
}
