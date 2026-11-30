import {
  AdminUser,
  DashboardMetrics,
  VerificationQueueItem,
  SafetyReportItem,
  PaymentLedgerItem,
  AuditLogItem,
} from '../types';

const BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:3000';

class AdminApiService {
  private token: string | null = null;

  constructor() {
    this.token = localStorage.getItem('admin_token');
  }

  setToken(token: string | null) {
    this.token = token;
    if (token) {
      localStorage.setItem('admin_token', token);
    } else {
      localStorage.removeItem('admin_token');
    }
  }

  getToken() {
    return this.token;
  }

  private async request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...(options.headers as Record<string, string>),
    };

    if (this.token) {
      headers['Authorization'] = `Bearer ${this.token}`;
    }

    const response = await fetch(`${BASE_URL}${endpoint}`, {
      ...options,
      headers,
    });

    if (!response.ok) {
      const err = await response.json().catch(() => ({}));
      throw new Error(err.message || `Request failed (${response.status})`);
    }

    return await response.json();
  }

  async login(email: string, password: string): Promise<{ accessToken: string; user: AdminUser }> {
    return this.request('/api/v1/admin/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
  }

  async getMetrics(): Promise<DashboardMetrics> {
    try {
      return await this.request('/api/v1/admin/metrics');
    } catch (_) {
      return {
        totalUsers: 0,
        verifiedUsers: 0,
        activeMatches: 0,
        totalRevenueEtb: 0,
        pendingVerifications: 0,
        openReports: 0,
      };
    }
  }

  async getVerificationQueue(): Promise<VerificationQueueItem[]> {
    try {
      const res = await this.request<{ queue: VerificationQueueItem[] }>('/api/v1/admin/verification');
      return res.queue || [];
    } catch (_) {
      return [];
    }
  }

  async getReports(): Promise<SafetyReportItem[]> {
    try {
      const res = await this.request<{ reports: SafetyReportItem[] }>('/api/v1/admin/reports');
      return res.reports || [];
    } catch (_) {
      return [];
    }
  }

  async updateReportStatus(reportId: string, status: string) {
    return this.request(`/api/v1/admin/reports/${reportId}`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    });
  }

  async executeModeration(data: { targetUserId: string; action: string; reason: string }) {
    return this.request('/api/v1/admin/moderation', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  async getPayments(): Promise<PaymentLedgerItem[]> {
    try {
      const res = await this.request<{ payments: PaymentLedgerItem[] }>('/api/v1/admin/payments');
      return res.payments || [];
    } catch (_) {
      return [];
    }
  }

  async getAuditLogs(): Promise<AuditLogItem[]> {
    try {
      const res = await this.request<{ auditLogs: AuditLogItem[] }>('/api/v1/admin/audit-logs');
      return res.auditLogs || [];
    } catch (_) {
      return [];
    }
  }
}

export const adminApi = new AdminApiService();
