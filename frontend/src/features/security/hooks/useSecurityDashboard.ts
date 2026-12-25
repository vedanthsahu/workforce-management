"use client";

import { useCallback, useEffect, useState } from "react";
import { getApiErrorMessage } from "@/lib/apiError";
import { useAuthContext } from "@/features/auth/context/AuthContext";
import { securityService } from "../services/security.service";
import { mapApiGuestVisitToVisitor, mapApiSummary } from "../utils/security.utils";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import type { SecurityDashboardSummary, Site, Visitor } from "../types/security.types";

const PAGE_SIZE = 10;

/**
 * Drives the whole Security Dashboard page.
 *
 * GET /guest-visits returns the stat-card `summary` and one page of table
 * `items`, so a single fetch covers both. Paging is done by the server.
 */
export const useSecurityDashboard = () => {
  const { user, isLoading: authLoading } = useAuthContext();

  const [summary, setSummary] = useState<SecurityDashboardSummary | null>(null);
  const [sites, setSites] = useState<Site[]>([]);
  // Unset until the live /sites list (and the logged-in user) resolve, then
  // auto-picks the employee's own home site — falling back to the first site
  // if they don't have one, or it isn't in this tenant's site list.
  const [selectedSiteId, setSelectedSiteId] = useState<string | undefined>(undefined);

  const [visitors, setVisitors] = useState<Visitor[]>([]);
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebouncedValue(search, 350);

  const [page, setPage] = useState(1);
  const [totalVisitors, setTotalVisitors] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // ── Sites (live /sites API) ──────────────────────────────────────────────
  useEffect(() => {
    securityService
      .getSites()
      .then((res) => setSites(res.map((s) => ({ id: s.site_id, name: s.site_name }))))
      .catch((err) => console.error("Error fetching sites", err));
  }, []);

  // Auto-select the logged-in employee's own site once both the site list
  // and the user profile have resolved, if nothing's picked yet.
  useEffect(() => {
    if (selectedSiteId || sites.length === 0 || authLoading) return;

    const homeSiteId = user?.home_site_id ?? undefined;
    const homeSite = homeSiteId ? sites.find((s) => s.id === homeSiteId) : undefined;
    setSelectedSiteId(homeSite?.id ?? sites[0].id);
  }, [sites, selectedSiteId, user, authLoading]);

  // ── Guest visits: one call → both summary + items ────────────────────────
  // `silent` keeps the current rows on screen (no skeleton) — used after a
  // check-in/out so only the affected row and the stat cards update.
  const fetchGuestVisits = useCallback(async ({ silent = false }: { silent?: boolean } = {}) => {
    try {
      if (!silent) setLoading(true);
      setError(null);

      const res = await securityService.getGuestVisits({
        visit_scope: "CURRENT",
        site_id: selectedSiteId,
        search: debouncedSearch || undefined,
        limit: PAGE_SIZE,
        page,
      });

      setSummary(mapApiSummary(res.summary));
      setVisitors(res.items.map(mapApiGuestVisitToVisitor));
      setTotalVisitors(res.pagination?.total ?? res.summary.total);
      setTotalPages(Math.max(1, res.pagination?.total_pages ?? 1));
    } catch (err) {
      console.error("Error fetching guest visits", err);
      setError(getApiErrorMessage(err, "We couldn't load the visitor dashboard. Please try again."));
    } finally {
      if (!silent) setLoading(false);
    }
  }, [selectedSiteId, debouncedSearch, page]);

  const refreshInBackground = useCallback(
    () => fetchGuestVisits({ silent: true }),
    [fetchGuestVisits]
  );

  // Wait for the site list to resolve (and auto-select) before fetching, so
  // this never briefly fetches an unscoped "all sites" result first.
  useEffect(() => {
    if (!selectedSiteId) return;
    fetchGuestVisits();
  }, [selectedSiteId, fetchGuestVisits]);

  // Jump back to page 1 whenever the filtered set changes
  useEffect(() => {
    setPage(1);
  }, [debouncedSearch, selectedSiteId]);

  const pageStart = totalVisitors === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const pageEnd = Math.min(page * PAGE_SIZE, totalVisitors);

  return {
    summary,
    sites,
    selectedSiteId,
    setSelectedSiteId,
    expectedVisitors: visitors,
    totalVisitors,
    totalPages,
    page,
    setPage,
    pageStart,
    pageEnd,
    search,
    setSearch,
    loading,
    error,
    refetch: refreshInBackground,
  };
};
