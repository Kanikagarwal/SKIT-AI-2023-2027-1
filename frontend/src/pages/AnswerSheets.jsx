
import { useEffect, useState } from "react"
import { Link } from "react-router-dom"
import { getTeacherAnswerSheets } from "../services/api"

function AnswerSheets() {
  const [sheets, setSheets] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")

  useEffect(() => {
    const fetchAnswerSheets = async () => {
      try {
        setLoading(true)
        setError("")

        const data = await getTeacherAnswerSheets()
        setSheets(Array.isArray(data) ? data : [])
      } catch (err) {
        setError(err.message || "Failed to load answer sheets.")
      } finally {
        setLoading(false)
      }
    }

    fetchAnswerSheets()
  }, [])

  const totalSheets = sheets.length

  const ocrCompleted = sheets.filter(
    (sheet) => sheet.ocr_status === "COMPLETED"
  ).length

  const evaluated = sheets.filter(
    (sheet) => sheet.evaluation_status === "COMPLETED"
  ).length

  const getStatusStyle = (status) => {
    if (status === "COMPLETED") {
      return "bg-emerald-500/10 text-emerald-400 border-emerald-500/20"
    }

    if (status === "FAILED") {
      return "bg-red-500/10 text-red-400 border-red-500/20"
    }

    if (status === "PROCESSING") {
      return "bg-blue-500/10 text-blue-400 border-blue-500/20"
    }

    return "bg-amber-500/10 text-amber-400 border-amber-500/20"
  }

  const formatStatus = (status) => {
    if (!status) return "Pending"

    return status
      .toLowerCase()
      .replaceAll("_", " ")
      .replace(/\b\w/g, (char) => char.toUpperCase())
  }

  const formatDate = (date) => {
    if (!date) return "N/A"

    return new Date(date).toLocaleDateString("en-IN", {
      day: "2-digit",
      month: "short",
      year: "numeric",
    })
  }

  return (
    <div className="min-h-screen bg-[#080D19] text-white">

      {/* Header */}
      <header className="h-14 bg-[#0B1220] border-b border-white/10 flex items-center justify-between px-7">
        <div>
          <h1 className="text-lg font-bold text-white">
            Answer Sheets
          </h1>

          <p className="text-[11px] text-slate-400">
            View and manage student answer sheets
          </p>
        </div>

        <Link
          to="/evaluations"
          className="text-sm font-medium text-slate-400 hover:text-blue-400 transition"
        >
          ← Back to Evaluations
        </Link>
      </header>

      {/* Main Content */}
      <main className="p-7">
        <div className="max-w-6xl mx-auto">

          {/* Page Intro */}
          <div className="mb-6">
            <h2 className="text-xl font-bold text-white">
              Student Answer Sheets
            </h2>

            <p className="text-sm text-slate-400 mt-1">
              View answer sheets submitted for your assigned examinations.
            </p>
          </div>

          {/* Stats */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6">

            <div className="bg-[#111B2D] border border-white/10 rounded-xl p-4">
              <p className="text-xs text-slate-400">
                Total Answer Sheets
              </p>

              <p className="text-2xl font-bold text-white mt-2">
                {totalSheets}
              </p>
            </div>

            <div className="bg-[#111B2D] border border-white/10 rounded-xl p-4">
              <p className="text-xs text-slate-400">
                OCR Completed
              </p>

              <p className="text-2xl font-bold text-blue-400 mt-2">
                {ocrCompleted}
              </p>
            </div>

            <div className="bg-[#111B2D] border border-white/10 rounded-xl p-4">
              <p className="text-xs text-slate-400">
                Evaluated
              </p>

              <p className="text-2xl font-bold text-emerald-400 mt-2">
                {evaluated}
              </p>
            </div>

          </div>

          {/* Answer Sheets Table */}
          <div className="bg-[#111B2D] border border-white/10 rounded-2xl shadow-lg shadow-black/10 overflow-hidden">

            <div className="p-5 border-b border-white/10">
              <h3 className="text-sm font-bold text-slate-200">
                Submitted Answer Sheets
              </h3>

              <p className="text-xs text-slate-400 mt-1">
                Answer sheets from students in your assigned exams.
              </p>
            </div>

            {loading ? (
              <div className="p-10 text-center text-sm text-slate-400">
                Loading answer sheets...
              </div>
            ) : error ? (
              <div className="p-8 text-center">
                <p className="text-sm text-red-400">{error}</p>
              </div>
            ) : sheets.length === 0 ? (
              <div className="p-10 text-center">
                <p className="text-sm font-semibold text-slate-300">
                  No answer sheets found
                </p>

                <p className="text-xs text-slate-500 mt-2">
                  Student submissions will appear here once they are uploaded.
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left">

                  <thead className="bg-[#0B1220]">
                    <tr className="text-[11px] text-slate-400">
                      <th className="px-5 py-4 font-semibold">Student</th>
                      <th className="px-5 py-4 font-semibold">Exam</th>
                      <th className="px-5 py-4 font-semibold">Subject</th>
                      <th className="px-5 py-4 font-semibold">File</th>
                      <th className="px-5 py-4 font-semibold">Upload Date</th>
                      <th className="px-5 py-4 font-semibold">OCR Status</th>
                      <th className="px-5 py-4 font-semibold">Evaluation</th>
                    </tr>
                  </thead>

                  <tbody className="divide-y divide-white/5">
                    {sheets.map((sheet) => (
                      <tr
                        key={sheet.id}
                        className="text-xs text-slate-300 hover:bg-[#16243A] transition"
                      >
                        <td className="px-5 py-4 font-semibold text-slate-200">
                          {sheet.student_name || "Unknown"}
                        </td>

                        <td className="px-5 py-4">
                          {sheet.exam_title || "N/A"}
                        </td>

                        <td className="px-5 py-4">
                          {sheet.subject || "N/A"}
                        </td>

                        <td className="px-5 py-4 max-w-48 truncate">
                          {sheet.file_name || "Unnamed file"}
                        </td>

                        <td className="px-5 py-4 whitespace-nowrap">
                          {formatDate(sheet.created_at)}
                        </td>

                        <td className="px-5 py-4">
                          <span className={`inline-block px-2.5 py-1 rounded-md border text-[10px] font-semibold ${getStatusStyle(sheet.ocr_status)}`}>
                            {formatStatus(sheet.ocr_status)}
                          </span>
                        </td>

                        <td className="px-5 py-4">
                          <span className={`inline-block px-2.5 py-1 rounded-md border text-[10px] font-semibold ${getStatusStyle(sheet.evaluation_status)}`}>
                            {formatStatus(sheet.evaluation_status)}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>

                </table>
              </div>
            )}

          </div>

          {/* AI Pipeline */}
          <div className="mt-5 bg-blue-500/10 border border-blue-500/20 rounded-xl px-4 py-3">
            <p className="text-xs font-semibold text-blue-300">
              AI Evaluation Pipeline
            </p>

            <p className="text-[11px] text-blue-400/80 mt-1">
              Upload → OCR Extraction → Answer Analysis → Semantic Similarity → Rubric Scoring → Teacher Review
            </p>
          </div>

        </div>
      </main>
    </div>
  )
}

export default AnswerSheets
