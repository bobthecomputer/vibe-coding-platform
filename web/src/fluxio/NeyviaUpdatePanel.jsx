import { useCallback, useEffect, useRef, useState } from "react";
import { isTauri } from "@tauri-apps/api/core";
import { relaunch } from "@tauri-apps/plugin-process";
import { check } from "@tauri-apps/plugin-updater";

const RELEASES_URL =
  "https://github.com/bobthecomputer/neyvia/releases";

function isTauriDesktop() {
  const location = globalThis.location;
  return Boolean(
    isTauri() ||
      globalThis.__TAURI_INTERNALS__ ||
      location?.protocol === "tauri:" ||
      location?.hostname === "tauri.localhost",
  );
}

function initialStatus() {
  if (!isTauriDesktop()) {
    return {
      phase: "browser",
      detail: "Signed desktop updates are available in the installed Neyvia app.",
    };
  }
  return {
    phase: "checking",
    detail: "Checking the signed Neyvia release feed…",
  };
}

function updateErrorDetail(error) {
  const message = String(error?.message || error || "").trim();
  if (/404|not found|failed to fetch|network/i.test(message)) {
    return "The signed release feed has not been published yet or is temporarily unreachable.";
  }
  return message || "The signed update check failed.";
}

export function NeyviaUpdatePanel() {
  const [status, setStatus] = useState(initialStatus);
  const [progress, setProgress] = useState(null);
  const updateRef = useRef(null);
  const mountedRef = useRef(true);

  const checkForUpdate = useCallback(async () => {
    if (!isTauriDesktop()) {
      setStatus(initialStatus());
      return;
    }
    setStatus({
      phase: "checking",
      detail: "Checking the signed Neyvia release feed…",
    });
    setProgress(null);
    try {
      const update = await check({ timeout: 15000 });
      if (!mountedRef.current) return;
      updateRef.current = update;
      if (!update) {
        setStatus({
          phase: "current",
          detail: "This device already has the newest signed Neyvia release.",
        });
        return;
      }
      setStatus({
        phase: "available",
        version: update.version,
        currentVersion: update.currentVersion,
        notes: update.body || "",
        detail: `Neyvia ${update.version} is ready to download and install.`,
      });
    } catch (error) {
      if (!mountedRef.current) return;
      updateRef.current = null;
      setStatus({
        phase: "error",
        detail: updateErrorDetail(error),
      });
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    void checkForUpdate();
    return () => {
      mountedRef.current = false;
      const update = updateRef.current;
      updateRef.current = null;
      if (update?.close) {
        void update.close().catch(() => undefined);
      }
    };
  }, [checkForUpdate]);

  const downloadAndInstall = useCallback(async () => {
    const update = updateRef.current;
    if (!update || status.phase !== "available") return;
    let downloaded = 0;
    let total = null;
    setStatus(current => ({
      ...current,
      phase: "downloading",
      detail: `Downloading signed Neyvia ${current.version}…`,
    }));
    try {
      await update.downloadAndInstall(event => {
        if (event.event === "Started") {
          total = Number(event.data?.contentLength || 0) || null;
          setProgress({ downloaded: 0, total, percent: 0 });
          return;
        }
        if (event.event === "Progress") {
          downloaded += Number(event.data?.chunkLength || 0);
          const percent = total
            ? Math.min(100, Math.round((downloaded / total) * 100))
            : null;
          setProgress({ downloaded, total, percent });
          return;
        }
        if (event.event === "Finished") {
          setProgress(current => ({
            downloaded: current?.total || current?.downloaded || downloaded,
            total: current?.total || total,
            percent: 100,
          }));
        }
      });
      setStatus(current => ({
        ...current,
        phase: "restart-required",
        detail:
          "The signed update is installed. Restart when your active work is at a safe checkpoint; Neyvia will recover durable missions after relaunch.",
      }));
    } catch (error) {
      setStatus(current => ({
        ...current,
        phase: "error",
        detail: updateErrorDetail(error),
      }));
    }
  }, [status.phase]);

  const restartApp = useCallback(async () => {
    if (!["restart-required", "restart-error"].includes(status.phase)) return;
    setStatus(current => ({
      ...current,
      phase: "restarting",
      detail: "Restarting Neyvia from your confirmed safe checkpoint…",
    }));
    try {
      await relaunch();
    } catch (error) {
      setStatus(current => ({
        ...current,
        phase: "restart-error",
        detail: `The update remains installed, but Neyvia could not restart automatically. Save your work and restart the app manually, or retry. ${updateErrorDetail(error)}`,
      }));
    }
  }, [status.phase]);

  const busy =
    status.phase === "checking" ||
    status.phase === "downloading" ||
    status.phase === "restarting";
  const action =
    status.phase === "available"
      ? downloadAndInstall
      : ["restart-required", "restart-error"].includes(status.phase)
        ? restartApp
        : checkForUpdate;
  const label =
    status.phase === "available"
      ? `Download and install Neyvia ${status.version}`
      : status.phase === "downloading"
        ? progress?.percent == null
          ? "Downloading signed update…"
          : `Downloading… ${progress.percent}%`
        : status.phase === "restart-required"
          ? "Restart Neyvia when ready"
          : status.phase === "restart-error"
            ? "Retry restart"
            : status.phase === "restarting"
              ? "Restarting Neyvia…"
          : status.phase === "checking"
            ? "Checking for updates…"
            : "Check for updates";

  return (
    <section
      aria-labelledby="neyvia-update-heading"
      className="neyvia-update-panel"
      data-neyvia-update-phase={status.phase}
    >
      <div className="neyvia-settings-section-head">
        <h3 id="neyvia-update-heading">Neyvia updates</h3>
        <p>
          The desktop verifies every update against Neyvia’s embedded signing
          public key before installation.
        </p>
      </div>
      <div className="neyvia-update-card">
        <div>
          <strong>{status.detail}</strong>
          {status.currentVersion ? (
            <span>Installed version: {status.currentVersion}</span>
          ) : null}
          {status.notes ? <p>{status.notes}</p> : null}
        </div>
        {status.phase === "downloading" && progress ? (
          <progress
            aria-label="Signed update download progress"
            max={progress.total || 100}
            value={progress.total ? progress.downloaded : undefined}
          />
        ) : null}
        {status.phase !== "browser" ? (
          <button
            className="neyvia-update-primary"
            disabled={busy}
            onClick={() => void action()}
            type="button"
          >
            {label}
          </button>
        ) : null}
        <a href={RELEASES_URL} rel="noreferrer" target="_blank">
          View signed releases on GitHub
        </a>
      </div>
    </section>
  );
}
