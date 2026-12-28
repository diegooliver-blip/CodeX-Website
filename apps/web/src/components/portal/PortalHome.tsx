"use client";

import { useEffect, useState } from "react";
import { portal } from "@/lib/portal-client";
import { HOME } from "./menu";

/** /portal has no screen of its own: each person lands where they work. */
export function PortalHome() {
  const [error, setError] = useState("");
  useEffect(() => {
    portal<{ role: string }>("me")
      .then((me) => window.location.replace(me.role === "admin" ? HOME.admin : HOME.editor))
      .catch((e: Error) => setError(e.message));
  }, []);
  return error ? <p className="text-danger" role="alert">{error}</p> : <p className="text-slate" role="status">Abriendo tu panel…</p>;
}
