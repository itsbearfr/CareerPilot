"use strict";

// Transport/presentation coordination only. Filtering and eligibility live in Python.
class OpportunitySearch {
  constructor(api) { this.api = api; this.sequence = 0; }
  async run(query, apply, fail, pending = () => {}, reload, replace) {
    const sequence = ++this.sequence;
    pending(true);
    try {
      let result;
      try {
        result = await this.api("/api/product/opportunities/query", query);
      } catch (error) {
        // Alerts/chat can advance the shared version. Refresh the full read snapshot once;
        // never retry a mutation, external action, or an uncertain result.
        if (error.code !== "stale_version_reload" || !reload || sequence !== this.sequence) throw error;
        const snapshot = await reload();
        if (sequence !== this.sequence) return;
        replace(snapshot);
        result = await this.api("/api/product/opportunities/query", {...query, expected_version:snapshot.version});
      }
      if (sequence === this.sequence) apply(result);
    } catch (error) {
      if (sequence === this.sequence) fail(error);
    } finally {
      if (sequence === this.sequence) pending(false);
    }
  }
}
