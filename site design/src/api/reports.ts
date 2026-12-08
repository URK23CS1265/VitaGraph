// Report API calls: upload, listing, and page provenance.

import { api, BASE_URL } from "./client";
import type { Report, ReportPage } from "../types";

export interface ReportStatus {
  id: string;
  status: string;
  page_count: number | null;
  chunk_count: number;
  error_message: string | null;
  file_hash?: string | null;
  job_id?: string | null;
}

export interface TrendPoint {
  date: string;
  value: number;
  unit?: string;
  flag: string;
  report_id?: string;
  page_number?: number;
}

export interface TrendData {
  test_name: string;
  unit: string;
  units?: string[];
  /** The series is printed in more than one unit: values are never converted or drawn on one axis. */
  unit_mismatch?: boolean;
  /** Dates on which reports disagree (an amended report or a repeat): both values are kept, neither is chosen. */
  conflict_dates?: string[];
  points: TrendPoint[];
  trend_direction: string;
  start_value: number | null;
  latest_value: number | null;
}

export interface ComparisonRow {
  test: string;
  category: string;
  unit: string;
  baseline: string | number | null;
  followup: string | number | null;
  baseline_unit?: string;
  followup_unit?: string;
  delta?: number;
  delta_label: string;
  /** The sign of the change only; whether a change is good is a clinical judgement the system does not make. */
  status: "higher" | "lower" | "unchanged" | "one_report" | "units_differ";
  citation: string;
}

export interface ComparisonSummary {
  higher: number;
  lower: number;
  unchanged: number;
  one_report: number;
  units_differ: number;
  total: number;
}

export interface ComparisonData {
  baseline_report_id: string | null;
  followup_report_id: string | null;
  baseline_filename: string | null;
  followup_filename: string | null;
  baseline_date: string | null;
  followup_date: string | null;
  rows: ComparisonRow[];
  summary: ComparisonSummary;
}

export interface DemoCohortResult {
  user_id: string;
  display_label: string;
  reports_ingested: number;
  report_ids: string[];
  nodes: number;
  edges: number;
  communities: number;
  modularity: number;
}

export interface MeasurementRow {
  test_name: string;
  category: string;
  value: number;
  unit: string;
  reference_range: string | null;
  range_low: number | null;
  range_high: number | null;
  flag: string;
  page_number: number;
  chunk_id: string;
  char_start: number;
  char_end: number;
  span_exact: boolean;
  /** printed: the report printed the flag; range: worked out from its printed range; none: nothing to judge against. */
  flag_basis?: "printed" | "range" | "none";
  range_printed?: boolean;
  /** The same test is printed again in this report with another value. */
  conflict?: boolean;
  alternate_values?: Array<{ value: number; unit: string; page_number: number }>;
}

export interface ChunkDetail {
  chunk_id: string;
  report_id: string;
  page_number: number;
  sequence: number;
  section: string | null;
  char_start: number;
  char_end: number;
  text: string;
}

export const reportsApi = {
  upload: (userId: string, file: File, jobId?: string, background: boolean = true, chunkSize?: number) => {
    const form = new FormData();
    form.append("user_id", userId);
    form.append("file", file);
    if (jobId) {
      form.append("job_id", jobId);
    }
    form.append("background", background ? "true" : "false");
    if (chunkSize !== undefined && chunkSize !== null) {
      form.append("chunk_size", String(chunkSize));
    }
    return api.upload<ReportStatus>("/api/reports/upload", form);
  },
  list: (userId: string) => api.get<Report[]>(`/api/reports?user_id=${encodeURIComponent(userId)}`),
  pages: (userId: string, reportId: string) =>
    api.get<ReportPage[]>(`/api/reports/${encodeURIComponent(reportId)}/pages?user_id=${encodeURIComponent(userId)}`),
  chunk: (userId: string, reportId: string, chunkId: string) =>
    api.get<ChunkDetail>(
      `/api/reports/${encodeURIComponent(reportId)}/chunks/${encodeURIComponent(chunkId)}?user_id=${encodeURIComponent(userId)}`
    ),
  measurements: (userId: string, reportId: string) =>
    api.get<MeasurementRow[]>(`/api/reports/${encodeURIComponent(reportId)}/measurements?user_id=${encodeURIComponent(userId)}`),
  pageImageUrl: (userId: string, reportId: string, pageNum: number, dpi: number = 110) =>
    `/api/reports/${encodeURIComponent(reportId)}/pages/${pageNum}/image?user_id=${encodeURIComponent(userId)}&dpi=${dpi}`,
  trends: (userId: string, test: string = "Hemoglobin") =>
    api.get<TrendData>(`/api/reports/${userId}/trends?test=${encodeURIComponent(test)}`),
  compare: (userId: string, baselineId?: string, followupId?: string) => {
    let url = `/api/reports/compare?user_id=${encodeURIComponent(userId)}`;
    if (baselineId) url += `&baseline_id=${encodeURIComponent(baselineId)}`;
    if (followupId) url += `&followup_id=${encodeURIComponent(followupId)}`;
    return api.get<ComparisonData>(url);
  },
  loadDemoCohort: () => api.post<DemoCohortResult>("/api/demo/cohort", {}),
  /** Address of the original uploaded file; opening it downloads the file. */
  fileUrl: (userId: string, reportId: string) =>
    `${BASE_URL}/api/reports/${encodeURIComponent(reportId)}/file?user_id=${encodeURIComponent(userId)}`,
  /** Delete one report with its pages, passages and search entries. Chats keep their words. */
  remove: (userId: string, reportId: string) =>
    api.del<{ deleted: string; filename: string; chunks_removed: number }>(
      `/api/reports/${encodeURIComponent(reportId)}?user_id=${encodeURIComponent(userId)}`
    ),
};
