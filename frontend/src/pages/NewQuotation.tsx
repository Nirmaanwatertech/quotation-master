import { useState, type DragEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api, type VendorUpload } from "../api";
import { useAuth } from "../auth";
import { ErrorNote, Field } from "../components/ui";

const ACCEPT = ".pdf,.docx,.png,.jpg,.jpeg";

export default function NewQuotation() {
  const { user, meta } = useAuth();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [city, setCity] = useState(user?.city === "ahmedabad" ? "ahmedabad" : "mumbai");
  const [manualSerial, setManualSerial] = useState(false);
  const [serial, setSerial] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [upload, setUpload] = useState<VendorUpload | null>(null);
  const [over, setOver] = useState(false);

  const serialValue = manualSerial && serial ? Number(serial) : undefined;

  async function createDirect(format: string) {
    setBusy(format);
    setError(null);
    try {
      const res = await api.post<{ id: number }>("/api/quotations", { quotation_format: format, city, serial: serialValue });
      await client.invalidateQueries({ queryKey: ["quotations"] });
      navigate(`/quotations/${res.id}`);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(null);
    }
  }

  async function sendFile(file: File) {
    setBusy("upload");
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      setUpload(await api.post<VendorUpload>("/api/vendor-uploads", form));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(null);
    }
  }

  async function createFromUpload() {
    if (!upload) return;
    setBusy("from-upload");
    setError(null);
    try {
      const res = await api.post<{ id: number }>(`/api/vendor-uploads/${upload.token}/quotation`, { city, serial: serialValue });
      await client.invalidateQueries({ queryKey: ["quotations"] });
      navigate(`/quotations/${res.id}?tab=vendor`);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(null);
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setOver(false);
    const file = e.dataTransfer.files[0];
    if (file) void sendFile(file);
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>New quotation</h1>
          <p>The issuing office decides the letterhead template and official seal.</p>
        </div>
      </div>
      <ErrorNote error={error} />
      <div className="card stack" style={{ marginBottom: 16 }}>
        <div className="row">
          <span className="field" style={{ fontWeight: 550 }}>
            Issuing office
          </span>
          <div className="segmented" role="radiogroup" aria-label="Issuing office">
            {(meta?.cities ?? [{ id: "mumbai", label: "Mumbai" }, { id: "ahmedabad", label: "Ahmedabad" }]).map((c) => (
              <button key={c.id} type="button" role="radio" aria-checked={city === c.id} className={city === c.id ? "on" : ""} onClick={() => setCity(c.id)}>
                {c.label}
              </button>
            ))}
          </div>
        </div>
        <label className="choice">
          <input type="checkbox" checked={manualSerial} onChange={(e) => setManualSerial(e.target.checked)} />
          Enter the quotation master serial myself
        </label>
        {manualSerial && (
          <div style={{ maxWidth: 220 }}>
            <Field label="Master serial">
              <input type="number" min={1} value={serial} onChange={(e) => setSerial(e.target.value)} />
            </Field>
          </div>
        )}
      </div>

      {upload ? (
        <div className="card stack">
          <div className="card-head">
            <div>
              <h2>Check the vendor document</h2>
              <p className="muted small" style={{ margin: "4px 0 0" }}>
                {upload.source_file} · {upload.page_count} pages · {upload.block_count} content blocks
                {upload.locked_count > 0 && ` · ${upload.locked_count} locked (replaced by your own pages)`}
              </p>
            </div>
            <div className="row">
              <button type="button" onClick={() => setUpload(null)}>
                Upload a different file
              </button>
              <button type="button" className="primary" disabled={busy === "from-upload"} onClick={() => void createFromUpload()}>
                {busy === "from-upload" ? "Creating…" : "Create quotation and pick content"}
              </button>
            </div>
          </div>
          {upload.warnings.map((w) => (
            <div key={w} className="alert warn">
              {w}
            </div>
          ))}
          {upload.page_count > 0 && (
            <div className="pages">
              {Array.from({ length: upload.page_count }, (_, i) => (
                <img key={i} src={`/api/vendor-uploads/${upload.token}/pages/${i + 1}`} alt={`Vendor page ${i + 1}`} loading="lazy" />
              ))}
            </div>
          )}
          <p className="muted small" style={{ margin: 0 }}>
            Next you choose which vendor content goes into your quotation.
          </p>
        </div>
      ) : (
        <div className="grid cols-3">
          {(meta?.formats ?? []).map((f) => (
            <div className="card format-card" key={f.key}>
              <h2>{f.label}</h2>
              <p>{f.description}</p>
              {f.requires_vendor_upload ? (
                <>
                  <div
                    className={`dropzone${over ? " over" : ""}`}
                    onDragOver={(e) => {
                      e.preventDefault();
                      setOver(true);
                    }}
                    onDragLeave={() => setOver(false)}
                    onDrop={onDrop}
                  >
                    {busy === "upload" ? (
                      <span className="row" style={{ justifyContent: "center" }}>
                        <span className="spinner" /> Reading the vendor document…
                      </span>
                    ) : (
                      <>
                        <div style={{ marginBottom: 8 }}>Drop the vendor quotation here</div>
                        <label className="btn primary">
                          Choose file
                          <input
                            type="file"
                            accept={ACCEPT}
                            hidden
                            onChange={(e) => {
                              const file = e.target.files?.[0];
                              if (file) void sendFile(file);
                              e.target.value = "";
                            }}
                          />
                        </label>
                        <div className="small muted" style={{ marginTop: 8 }}>
                          PDF, DOCX, PNG or JPG · up to 25 MB
                        </div>
                        <p className="small muted">
                          Component lists, plant specification tables and itemised vendor quotations are supported.
                          Review scanned values before use. Enter your selling prices separately.
                        </p>
                      </>
                    )}
                  </div>
                  <button type="button" disabled={!!busy} onClick={() => void createDirect(f.key)}>
                    {busy === f.key ? "Creating…" : "Enter manually instead"}
                  </button>
                </>
              ) : (
                <button type="button" className="primary" disabled={!!busy} onClick={() => void createDirect(f.key)}>
                  {busy === f.key ? "Creating…" : `Start ${f.label.split("(")[0].trim()}`}
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </>
  );
}
