import { useEffect, useState } from "react";
import DEV_MOCK_RESEARCHES from "../data/devMockResearches";
import { isDevBypass } from "./devBypass";

export interface Catalog {
  colleges: { id: string; name: string }[];
  /** `colleges` holds the ids of the colleges a department belongs to. */
  departments: { id: string; name: string; colleges: string[] }[];
}

/** In the local design preview without a backend: the names the mock listings use. */
function mockCatalog(): Catalog {
  const names = (pick: (r: (typeof DEV_MOCK_RESEARCHES)[number]) => string[] | undefined) =>
    [...new Set(DEV_MOCK_RESEARCHES.flatMap((r) => pick(r) ?? []))].sort();
  return {
    colleges: names((r) => r.college).map((name) => ({ id: name, name })),
    departments: names((r) => r.department).map((name) => ({ id: name, name, colleges: [] })),
  };
}

let pending: Promise<Catalog> | null = null;

/**
 * The colleges and departments listings can be tagged with. Fetched once per
 * page load and shared; the API and the browser also cache it for an hour.
 */
export function fetchCatalog(): Promise<Catalog> {
  pending ??= fetch("/api/catalog")
    .then(async (res) => {
      if (!res.ok) throw new Error(res.statusText);
      return (await res.json()) as Catalog;
    })
    .catch((err) => {
      if (isDevBypass) return mockCatalog();
      pending = null; // let the next caller retry
      throw err;
    });
  return pending;
}

/** The catalog, or null while it loads; `error` is true if it couldn't be loaded. */
export function useCatalog(): { catalog: Catalog | null; error: boolean } {
  const [state, setState] = useState<{ catalog: Catalog | null; error: boolean }>({ catalog: null, error: false });
  useEffect(() => {
    let active = true;
    fetchCatalog()
      .then((catalog) => active && setState({ catalog, error: false }))
      .catch((err) => {
        console.error(err);
        if (active) setState({ catalog: null, error: true });
      });
    return () => {
      active = false;
    };
  }, []);
  return state;
}
