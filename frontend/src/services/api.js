
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

const getAuthHeaders = () => {
  const token = localStorage.getItem("evalai_token");

  if (!token) {
    throw new Error("Authentication token not found. Please log in again.");
  }

  return {
    Authorization: `Bearer ${token}`,
    "Content-Type": "application/json",
  };
};

const fetchAPI = async (endpoint, errorMessage) => {
  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    method: "GET",
    headers: getAuthHeaders(),
  });

  const data = await response.json().catch(() => null);

  if (!response.ok) {
    throw new Error(data?.detail || errorMessage);
  }

  return data;
};

// ADMIN APIs

export const getAllUsers = async () => {
  return fetchAPI("/api/users/", "Failed to fetch users");
};

export const getEvaluationStats = async () => {
  return fetchAPI(
    "/api/answer-sheets/evaluation-stats",
    "Failed to fetch evaluation statistics"
  );
};

export const getAnswerSheetStats = async () => {
  return fetchAPI(
    "/api/answer-sheets/stats",
    "Failed to fetch answer sheet statistics"
  );
};

export const getRecentActivity = async () => {
  return fetchAPI(
    "/api/answer-sheets/recent-activity",
    "Failed to fetch recent activity"
  );
};

// TEACHER DASHBOARD APIs

export const getTeacherProfile = async () => {
  return fetchAPI(
    "/api/teacher/dashboard/profile",
    "Failed to fetch teacher profile"
  );
};

export const getTeacherDashboardStats = async () => {
  return fetchAPI(
    "/api/teacher/dashboard/stats",
    "Failed to fetch teacher dashboard statistics"
  );
};

export const getRecentTeacherEvaluations = async () => {
  return fetchAPI(
    "/api/teacher/dashboard/recent-evaluations",
    "Failed to fetch recent teacher evaluations"
  );
};
export const getTeacherAnswerSheets = async () => {
  return fetchAPI(
    "/api/teacher/dashboard/answer-sheets",
    "Failed to fetch teacher answer sheets"
  );
};