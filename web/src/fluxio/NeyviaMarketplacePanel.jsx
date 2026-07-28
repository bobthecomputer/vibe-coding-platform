import { useEffect, useMemo, useRef, useState } from "react";
import { PackageOpen, RefreshCw, ShieldCheck, X } from "lucide-react";

import {
  MARKETPLACE_BACKEND_COMMANDS,
  MARKETPLACE_UNAVAILABLE,
  loadMarketplaceView,
  marketplaceStateTone,
  runMarketplaceLifecycleAction,
  shortMarketplaceIdentity,
} from "./neyviaMarketplaceModel.js";
import {
  NEYVIA_APPLICATION_COMMANDS,
  resolveApplicationEmbedding,
} from "./neyviaApplicationContract.js";
import { openNeyviaEmbeddedWorkspace } from "./NeyviaEcosystemHost.jsx";
import { NeyviaToolIcon } from "./NeyviaToolVisuals.jsx";
import "./neyviaMarketplace.css";

async function callNeyvia(command, payload = {}) {
  const response = await fetch("/api/backend", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ command, payload }),
  });
  const result = await response.json();
  if (!response.ok || !result?.ok) {
    throw new Error(result?.error || `${command} failed`);
  }
  return result.data;
}

function EvidenceRow({ label, state, detail, tone = "neutral" }) {
  return (
    <div className="neyvia-marketplace-evidence-row" data-tone={tone}>
      <span>{label}</span>
      <strong>{state}</strong>
      <p>{detail}</p>
    </div>
  );
}

function PackageDetail({ item, busyAction, actionError, onAction }) {
  if (!item) {
    return (
      <div className="neyvia-marketplace-empty" data-state="empty">
        <PackageOpen aria-hidden="true" size={24} />
        <strong>No installed package selected</strong>
        <p>The reviewed catalog may legitimately be empty on a fresh installation.</p>
      </div>
    );
  }

  return (
    <article className="neyvia-marketplace-detail" data-marketplace-detail={item.id}>
      <header>
        <div>
          <span className="neyvia-marketplace-kicker">Installed package</span>
          <h3>{item.name}</h3>
          <p>{item.summary}</p>
        </div>
        <span className="neyvia-marketplace-status" data-tone={item.tone}>
          {item.state}
        </span>
      </header>

      <dl className="neyvia-marketplace-facts">
        <div>
          <dt>Version</dt>
          <dd data-marketplace-version={item.version}>{item.version}</dd>
        </div>
        <div>
          <dt>Previous</dt>
          <dd data-marketplace-previous={item.previousVersion || "none"}>
            {item.previousVersion || MARKETPLACE_UNAVAILABLE}
          </dd>
        </div>
        <div>
          <dt>Publisher</dt>
          <dd>{item.publisher.name}</dd>
        </div>
        <div>
          <dt>Capabilities</dt>
          <dd>{item.capabilityCount ?? MARKETPLACE_UNAVAILABLE}</dd>
        </div>
      </dl>

      <section aria-labelledby="neyvia-marketplace-package-security">
        <div className="neyvia-marketplace-section-heading">
          <div>
            <span className="neyvia-marketplace-kicker">Acceptance evidence</span>
            <h4 id="neyvia-marketplace-package-security">Trust and package state</h4>
          </div>
          <ShieldCheck aria-hidden="true" size={18} />
        </div>
        <div className="neyvia-marketplace-evidence">
          <EvidenceRow
            detail={item.trust.detail}
            label="Publisher trust"
            state={item.trust.state}
            tone={item.trust.state === "Trusted" ? "good" : "warn"}
          />
          <EvidenceRow
            detail={`${item.signature.detail} Cosign tool: ${
              item.signature.toolReady ? "verified locally" : "unavailable or hash mismatch"
            }.`}
            label="Signature receipt"
            state={item.signature.state}
            tone={
              item.signature.state === "Verified"
                ? "good"
                : item.signature.toolReady
                  ? "neutral"
                  : "warn"
            }
          />
          <EvidenceRow
            detail={item.staging.detail}
            label="Staged activation"
            state={item.staging.state}
            tone={item.staging.state === "Staged" ? "warn" : "neutral"}
          />
          <EvidenceRow
            detail={
              item.blockedReasons.length
                ? item.blockedReasons.join(" · ")
                : "No integrity or security blocker is reported by the installed catalog."
            }
            label="Runtime gate"
            state={item.blocked ? "Blocked" : item.state}
            tone={item.blocked ? "blocked" : marketplaceStateTone(item.state)}
          />
        </div>
      </section>

      <section aria-labelledby="neyvia-marketplace-package-publisher">
        <span className="neyvia-marketplace-kicker">Manifest identity</span>
        <h4 id="neyvia-marketplace-package-publisher">Publisher</h4>
        <p>{item.publisher.id}</p>
        <code title={item.publisher.identity}>{shortMarketplaceIdentity(item.publisher.identity)}</code>
      </section>

      <section aria-labelledby="neyvia-marketplace-package-permissions">
        <span className="neyvia-marketplace-kicker">Declared scope</span>
        <h4 id="neyvia-marketplace-package-permissions">Permissions</h4>
        {item.permissions.length ? (
          <ul className="neyvia-marketplace-permissions">
            {item.permissions.map((permission, index) => {
              const value =
                typeof permission === "string"
                  ? permission
                  : permission?.permission || permission?.name || MARKETPLACE_UNAVAILABLE;
              return <li key={`${value}-${index}`}>{value}</li>;
            })}
          </ul>
        ) : (
          <p>{MARKETPLACE_UNAVAILABLE} by the installed catalog.</p>
        )}
      </section>

      <div className="neyvia-marketplace-activation" data-marketplace-actions="true">
        <div className="neyvia-marketplace-action-row">
          <button
            data-marketplace-action="activate"
            disabled={!item.actions.activate || Boolean(busyAction)}
            onClick={() => onAction("activate")}
            title={item.activation.detail}
            type="button"
          >
            {busyAction === "activate" ? "Activating…" : "Activate"}
          </button>
          <button
            data-marketplace-action="disable"
            disabled={!item.actions.disable || Boolean(busyAction)}
            onClick={() => onAction("disable")}
            type="button"
          >
            {busyAction === "disable" ? "Disabling…" : "Disable"}
          </button>
          <button
            data-marketplace-action="rollback"
            disabled={!item.actions.rollback || Boolean(busyAction)}
            onClick={() => onAction("rollback")}
            title={
              item.previousVersion
                ? `Roll back to ${item.previousVersion}`
                : "No previous verified version"
            }
            type="button"
          >
            {busyAction === "rollback" ? "Rolling back…" : "Rollback"}
          </button>
        </div>
        <p data-marketplace-action-detail="true">{item.activation.detail}</p>
        {actionError ? (
          <p className="neyvia-marketplace-action-error" data-marketplace-action-error="true">
            {actionError}
          </p>
        ) : null}
      </div>
    </article>
  );
}

/**
 * Two developer propositions, stated as different things.
 *
 * An SDK application is an independent product that uses Neyvia services; it
 * never renders Neyvia surfaces and is not a marketplace application. An
 * ecosystem application is built through Neyvia, declares where it may embed,
 * and only connects its declared capabilities once it is active.
 */
function ApplicationsPanel({
  registry,
  error,
  busyApplicationId,
  applicationMessage,
  onApplicationAction,
  onOpenApplication,
}) {
  const propositions = registry?.propositions || [];
  const available = registry?.availableApplications || [];
  const bundledIds = new Set(available.map(item => item.applicationId));
  const ecosystem = (registry?.ecosystemApplications || []).filter(
    item => !bundledIds.has(item.applicationId),
  );
  const sdk = registry?.sdkApplications || [];
  const bindings = new Map((registry?.bindings || []).map(item => [item.applicationId, item]));

  return (
    <section
      aria-labelledby="neyvia-marketplace-applications-tab"
      id="neyvia-marketplace-applications"
      role="tabpanel"
    >
      <div className="neyvia-marketplace-disclosure">
        <strong>Two directions of integration</strong>
        <p>{registry?.disclosure || "Waiting for the application registry."}</p>
      </div>

      {error ? (
        <div aria-live="polite" className="neyvia-marketplace-errors">
          <p>{error}</p>
        </div>
      ) : null}

      <div className="neyvia-marketplace-section-heading">
        <div>
          <span className="neyvia-marketplace-kicker">Integrated with Neyvia</span>
          <h4>{available.length} applications</h4>
        </div>
      </div>
      <p className="neyvia-marketplace-gate-note">
        Bundled workspaces activate locally. Independent apps name their public source and
        pinned release; Neyvia verifies the declared SHA-256 and disables package scripts
        before installation.
      </p>
      {available.length ? (
        <ul className="neyvia-marketplace-app-catalog" aria-label="Available Neyvia applications">
          {available.map(item => {
            const busy = busyApplicationId === item.applicationId;
            const hostReady =
              item?.launch?.kind !== "mcp-app" || Boolean(item?.entryPointUrl);
            return (
              <li
                data-application-installed={item.installed ? "true" : "false"}
                data-application-marketplace-id={item.applicationId}
                key={item.applicationId}
              >
                <span className="neyvia-marketplace-app-icon" aria-hidden="true">
                  <NeyviaToolIcon size={19} toolId={item.iconToolId || item.applicationId} />
                </span>
                <div className="neyvia-marketplace-app-copy">
                  <small>{item.category || "Application"}</small>
                  <strong>{item.name}</strong>
                  <p>{item.summary}</p>
                  <em>{item.integrity}</em>
                </div>
                <div className="neyvia-marketplace-app-actions">
                  <span data-tone={item.installed ? "good" : "neutral"}>
                    {item.installed ? "Installed" : "Available"}
                  </span>
                  {item.installed ? (
                    <>
                      <button
                        data-application-action="open"
                        data-application-id={item.applicationId}
                        disabled={busy || !hostReady}
                        onClick={() => onOpenApplication(item)}
                        title={
                          hostReady
                            ? "Open application"
                            : "Runtime installed; the Neyvia MCP App iframe host is not connected yet."
                        }
                        type="button"
                      >
                        {hostReady ? "Open" : "Host pending"}
                      </button>
                      <button
                        data-application-action="uninstall"
                        data-application-id={item.applicationId}
                        disabled={busy}
                        onClick={() => onApplicationAction("uninstall", item)}
                        type="button"
                      >
                        {busy ? "Removing…" : "Remove"}
                      </button>
                    </>
                  ) : (
                    <button
                      data-application-action="install"
                      data-application-id={item.applicationId}
                      disabled={busy}
                      onClick={() => onApplicationAction("install", item)}
                      type="button"
                    >
                      {busy ? "Installing…" : "Install"}
                    </button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
        <div className="neyvia-marketplace-empty" data-state="empty">
          <PackageOpen aria-hidden="true" size={22} />
          <strong>Bundled application catalog unavailable</strong>
          <p>No application is invented when the backend does not report the signed bundle.</p>
        </div>
      )}
      {applicationMessage ? (
        <p className="neyvia-marketplace-application-message" role="status">
          {applicationMessage}
        </p>
      ) : null}

      <ul className="neyvia-marketplace-propositions">
        {propositions.map(item => (
          <li key={item.id} data-application-kind={item.id}>
            <strong>{item.label}</strong>
            <p>{item.summary}</p>
            <small>{item.publication}</small>
            <code>{(item.services || []).join(" · ")}</code>
          </li>
        ))}
      </ul>

      <div className="neyvia-marketplace-section-heading">
        <div>
          <span className="neyvia-marketplace-kicker">Third-party packages</span>
          <h4>{ecosystem.length} installed</h4>
        </div>
      </div>
      {ecosystem.length ? (
        <ul className="neyvia-marketplace-applications">
          {ecosystem.map(item => {
            const binding = bindings.get(item.applicationId);
            return (
              <li key={item.applicationId} data-application-id={item.applicationId}>
                <div>
                  <strong>{item.name}</strong>
                  <small>{item.version || MARKETPLACE_UNAVAILABLE}</small>
                </div>
                <p>{item.summary || "No summary in the installed manifest."}</p>
                <dl>
                  <div>
                    <dt>Surfaces</dt>
                    <dd>{item.surfaces.length ? item.surfaces.join(", ") : "None declared"}</dd>
                  </div>
                  <div>
                    <dt>Presentations</dt>
                    <dd>{item.presentations.length ? item.presentations.join(", ") : "None declared"}</dd>
                  </div>
                  <div>
                    <dt>Connected capabilities</dt>
                    <dd>
                      {binding
                        ? `${binding.capabilities.length} — ${binding.detail}`
                        : "Not reported"}
                    </dd>
                  </div>
                </dl>
                {item.problems.length ? (
                  <ul className="neyvia-marketplace-application-problems">
                    {item.problems.map(problem => (
                      <li key={problem}>{problem}</li>
                    ))}
                  </ul>
                ) : null}
                {/*
                  An application opens through the same embedded-workspace
                  contract as every other content type, carrying its identity,
                  activation state and declared presentation. A tile alone never
                  claims the application is active.
                */}
                {(() => {
                  const zone = item.surfaces[0] || "";
                  const embedding = zone ? resolveApplicationEmbedding(item, zone) : { allowed: false, reason: "No declared surface." };
                  if (!embedding.allowed) {
                    return <p className="neyvia-marketplace-application-note">{embedding.reason}</p>;
                  }
                  return (
                    <button
                      data-application-open={item.applicationId}
                      onClick={() =>
                        openNeyviaEmbeddedWorkspace({
                          adapterId: embedding.adapterId,
                          title: item.name,
                          subtitle: `${item.kindLabel} · ${zone}`,
                          presentation: embedding.presentation,
                          permissions: { grants: [...(embedding.permissions || [])] },
                          context: {
                            applicationId: item.applicationId,
                            applicationState: binding?.state || "installed",
                            presentation: embedding.presentation,
                            zoneId: zone,
                          },
                          contentRef: { url: item.entryPointUrl || null },
                        })
                      }
                      type="button"
                    >
                      Open here
                    </button>
                  );
                })()}
              </li>
            );
          })}
        </ul>
      ) : (
        <div className="neyvia-marketplace-empty" data-state="empty">
          <PackageOpen aria-hidden="true" size={22} />
          <strong>No third-party applications installed</strong>
          <p>Use the signed local-package flow when you have a reviewed .nymod package.</p>
        </div>
      )}

      <div className="neyvia-marketplace-section-heading">
        <div>
          <span className="neyvia-marketplace-kicker">SDK applications</span>
          <h4>{sdk.length} registered</h4>
        </div>
      </div>
      {sdk.length ? (
        <ul className="neyvia-marketplace-applications">
          {sdk.map(item => (
            <li key={item.applicationId} data-application-id={item.applicationId}>
              <div>
                <strong>{item.name}</strong>
                <small>Independent product</small>
              </div>
              <p>{item.summary || "Uses Neyvia services through the SDK."}</p>
              <dl>
                <div>
                  <dt>Adopted services</dt>
                  <dd>{item.services.length ? item.services.join(", ") : "None declared"}</dd>
                </div>
              </dl>
            </li>
          ))}
        </ul>
      ) : (
        <div className="neyvia-marketplace-empty" data-state="empty">
          <PackageOpen aria-hidden="true" size={22} />
          <strong>No SDK applications registered here</strong>
          <p>Using the SDK does not make an application a marketplace package.</p>
        </div>
      )}
    </section>
  );
}

export function NeyviaMarketplacePanel({
  open = false,
  onClose,
  onOpenPanel,
  onSetSurface,
  callBackend = callNeyvia,
}) {
  const [phase, setPhase] = useState("idle");
  const [view, setView] = useState(null);
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [tab, setTab] = useState("applications");
  const [busyAction, setBusyAction] = useState("");
  const [actionError, setActionError] = useState("");
  const [installPaths, setInstallPaths] = useState({
    manifestPath: "",
    archivePath: "",
    publicKeyPath: "",
  });
  const [installMessage, setInstallMessage] = useState("");
  const [applicationRegistry, setApplicationRegistry] = useState(null);
  const [applicationError, setApplicationError] = useState("");
  const [busyApplicationId, setBusyApplicationId] = useState("");
  const [applicationMessage, setApplicationMessage] = useState("");
  const dialogRef = useRef(null);

  const refresh = async () => {
    setPhase("loading");
    const next = await loadMarketplaceView(callBackend);
    setView(next);
    setPhase(next.catalogSchema || next.toolchainSchema ? "ready" : "unavailable");
  };

  useEffect(() => {
    if (!open) return undefined;
    void refresh();
    return undefined;
  }, [open]);

  // The two developer propositions are separate records, not one merged list:
  // ecosystem applications come from the installed catalog, SDK applications
  // from local SDK registrations. Neither is invented when its source is empty.
  const refreshApplications = async () => {
    setApplicationError("");
    try {
      setApplicationRegistry(await callBackend(NEYVIA_APPLICATION_COMMANDS.registry, {}));
    } catch (error) {
      setApplicationError(String(error?.message || error));
    }
  };

  useEffect(() => {
    if (!open || tab !== "applications") return undefined;
    let cancelled = false;
    setApplicationError("");
    callBackend(NEYVIA_APPLICATION_COMMANDS.registry, {})
      .then(data => {
        if (!cancelled) setApplicationRegistry(data);
      })
      .catch(error => {
        if (!cancelled) setApplicationError(String(error?.message || error));
      });
    return () => {
      cancelled = true;
    };
  }, [open, tab, callBackend]);

  const onBundledApplicationAction = async (action, item) => {
    if (!item?.applicationId) return;
    setBusyApplicationId(item.applicationId);
    setApplicationError("");
    setApplicationMessage("");
    try {
      const command =
        action === "install"
          ? NEYVIA_APPLICATION_COMMANDS.installBundledApplication
          : NEYVIA_APPLICATION_COMMANDS.uninstallBundledApplication;
      const receipt = await callBackend(command, {
        applicationId: item.applicationId,
        requestedBy: "marketplace-panel",
      });
      setApplicationMessage(`${item.name}: ${receipt.detail || `${action} complete.`}`);
      await refreshApplications();
    } catch (error) {
      setApplicationError(String(error?.message || error));
    } finally {
      setBusyApplicationId("");
    }
  };

  const onOpenBundledApplication = item => {
    const launch = item?.launch || {};
    if (launch.kind === "surface" && launch.target) {
      onSetSurface?.(launch.target);
      onClose?.();
      return;
    }
    if (launch.kind === "panel" && launch.target) {
      onOpenPanel?.(launch.target);
      return;
    }
    if (launch.kind === "mcp-app") {
      setApplicationError(
        `${item?.name || "Application"} is installed and agent-callable, but the secure MCP App iframe host is not connected yet.`,
      );
      return;
    }
    if (launch.kind === "embedded-web" && launch.target) {
      openNeyviaEmbeddedWorkspace({
        adapterId: "marketplace-app",
        title: item.name,
        subtitle: `${item.category || "Neyvia application"} · live workspace`,
        presentation: "fullscreen",
        permissions: { grants: [...(item.permissions || [])] },
        context: {
          applicationId: item.applicationId,
          applicationState: item.state || "active",
          presentation: "fullscreen",
          zoneId: item.surfaces?.[0] || "orchestration",
        },
        contentRef: { url: launch.target },
      });
      onClose?.();
      return;
    }
    setApplicationError(`${item?.name || "Application"} has no verified launch target.`);
  };

  useEffect(() => {
    if (!open) return undefined;
    const previousFocus = document.activeElement;
    dialogRef.current?.focus();
    const onKeyDown = event => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose?.();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      if (previousFocus instanceof HTMLElement && document.contains(previousFocus)) {
        previousFocus.focus();
      }
    };
  }, [open, onClose]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const modules = view?.modules || [];
    if (!needle) return modules;
    return modules.filter(item =>
      [item.name, item.id, item.summary, item.publisher.name, item.publisher.id, item.state]
        .join(" ")
        .toLowerCase()
        .includes(needle),
    );
  }, [query, view]);

  const selected =
    filtered.find(item => item.id === selectedId) || filtered[0] || null;

  const onLifecycleAction = async action => {
    if (!selected) return;
    setBusyAction(action);
    setActionError("");
    try {
      await runMarketplaceLifecycleAction(callBackend, action, selected);
      await refresh();
    } catch (error) {
      setActionError(String(error?.message || error));
    } finally {
      setBusyAction("");
    }
  };

  const onInstall = async event => {
    event.preventDefault();
    setBusyAction("install");
    setInstallMessage("");
    setActionError("");
    try {
      const manifestPath = installPaths.manifestPath.trim();
      const archivePath = installPaths.archivePath.trim();
      if (!manifestPath || !archivePath) {
        throw new Error("Manifest path and archive path are required");
      }
      const install = await callBackend(MARKETPLACE_BACKEND_COMMANDS.installFromPaths, {
        manifestPath,
        archivePath,
        publicKeyPath: installPaths.publicKeyPath.trim() || undefined,
        approvedBy: "marketplace-panel",
        activate: false,
      });
      if (install?.blockedBy?.length) {
        throw new Error(`Install blocked: ${install.blockedBy.join(", ")}`);
      }
      setInstallMessage(
        `Installed ${install.moduleId}@${install.version} (${install.status}). Activation remains a separate attested step.`,
      );
      setSelectedId(String(install.moduleId || ""));
      await refresh();
    } catch (error) {
      setActionError(String(error?.message || error));
    } finally {
      setBusyAction("");
    }
  };

  if (!open) return null;

  return (
    <div
      aria-labelledby="neyvia-marketplace-title"
      aria-modal="true"
      className="neyvia-overlay is-wide"
      data-neyvia-overlay="true"
      data-neyvia-panel="marketplace"
      role="presentation"
    >
      <button
        aria-label="Close Marketplace backdrop"
        className="neyvia-overlay-backdrop"
        onClick={onClose}
        type="button"
      />
      <div
        aria-modal="true"
        className="neyvia-overlay-card neyvia-marketplace-dialog"
        ref={dialogRef}
        role="dialog"
        tabIndex={-1}
      >
        <header>
          <div>
            <h2 id="neyvia-marketplace-title">Marketplace</h2>
            <p>Bundled Neyvia apps plus reviewed local package controls.</p>
          </div>
          <button aria-label="Close Marketplace" onClick={onClose} type="button">
            <X aria-hidden="true" size={16} />
          </button>
        </header>

        <div className="neyvia-overlay-body">
          <div className="neyvia-marketplace" data-neyvia-marketplace="true" data-state={phase}>
            <div className="neyvia-marketplace-toolbar">
              <div aria-label="Marketplace sections" className="neyvia-marketplace-tabs" role="tablist">
                {[
                  ["applications", "Apps"],
                  ["packages", "Local packages"],
                  ["gates", "Security gates"],
                ].map(([id, label]) => (
                  <button
                    aria-controls={`neyvia-marketplace-${id}`}
                    aria-selected={tab === id}
                    id={`neyvia-marketplace-${id}-tab`}
                    key={id}
                    onClick={() => setTab(id)}
                    role="tab"
                    tabIndex={tab === id ? 0 : -1}
                    type="button"
                  >
                    {label}
                  </button>
                ))}
              </div>
              <button disabled={phase === "loading"} onClick={() => void refresh()} type="button">
                <RefreshCw aria-hidden="true" size={14} />
                {phase === "loading" ? "Loading…" : "Refresh"}
              </button>
            </div>

            <div className="neyvia-marketplace-disclosure" data-tone="warn">
              <strong>Signed apps and local lifecycle</strong>
              <p>{view?.sourceDisclosure || "Waiting for reviewed marketplace snapshots."}</p>
            </div>

            {view?.errors?.length ? (
              <div aria-live="polite" className="neyvia-marketplace-errors">
                {view.errors.map(error => <p key={error}>{error}</p>)}
              </div>
            ) : null}

            {tab === "packages" ? (
              <section
                aria-labelledby="neyvia-marketplace-packages-tab"
                id="neyvia-marketplace-packages"
                role="tabpanel"
              >
                <div className="neyvia-marketplace-summary">
                  <div><strong>{view?.moduleCount ?? "—"}</strong><span>Installed</span></div>
                  <div><strong>{view?.activeCount ?? "—"}</strong><span>Active</span></div>
                  <div><strong>{view?.disabledCount ?? "—"}</strong><span>Disabled</span></div>
                  <div><strong>{view?.blockedCount ?? "—"}</strong><span>Blocked</span></div>
                </div>

                <form
                  className="neyvia-marketplace-install"
                  data-marketplace-install="true"
                  onSubmit={event => void onInstall(event)}
                >
                  <div className="neyvia-marketplace-section-heading">
                    <div>
                      <span className="neyvia-marketplace-kicker">Install</span>
                      <h4>Signed local package</h4>
                    </div>
                  </div>
                  <label>
                    <span>Manifest path</span>
                    <input
                      data-marketplace-install-field="manifestPath"
                      onChange={event =>
                        setInstallPaths(current => ({
                          ...current,
                          manifestPath: event.target.value,
                        }))
                      }
                      placeholder="C:/path/manifest.json"
                      value={installPaths.manifestPath}
                    />
                  </label>
                  <label>
                    <span>Archive path (.nymod)</span>
                    <input
                      data-marketplace-install-field="archivePath"
                      onChange={event =>
                        setInstallPaths(current => ({
                          ...current,
                          archivePath: event.target.value,
                        }))
                      }
                      placeholder="C:/path/package.nymod"
                      value={installPaths.archivePath}
                    />
                  </label>
                  <label>
                    <span>Publisher public key (optional trust bind)</span>
                    <input
                      data-marketplace-install-field="publicKeyPath"
                      onChange={event =>
                        setInstallPaths(current => ({
                          ...current,
                          publicKeyPath: event.target.value,
                        }))
                      }
                      placeholder="C:/path/publisher.pub"
                      value={installPaths.publicKeyPath}
                    />
                  </label>
                  <button
                    data-marketplace-action="install"
                    disabled={Boolean(busyAction)}
                    type="submit"
                  >
                    {busyAction === "install" ? "Installing…" : "Install package"}
                  </button>
                  {installMessage ? (
                    <p data-marketplace-install-message="true">{installMessage}</p>
                  ) : null}
                </form>

                {phase === "loading" && !view ? (
                  <div className="neyvia-marketplace-empty" data-state="loading">
                    <RefreshCw aria-hidden="true" size={22} />
                    <strong>Loading reviewed snapshots…</strong>
                  </div>
                ) : (
                  <>
                    <label className="neyvia-marketplace-search">
                      <span>Filter installed packages</span>
                      <input
                        onChange={event => setQuery(event.target.value)}
                        placeholder="Name, publisher, state…"
                        type="search"
                        value={query}
                      />
                    </label>
                    <div className="neyvia-marketplace-split">
                      <ul aria-label="Installed marketplace packages" className="neyvia-marketplace-list">
                        {filtered.map(item => (
                          <li key={item.id}>
                            <button
                              aria-current={selected?.id === item.id ? "true" : undefined}
                              data-marketplace-module={item.id}
                              data-marketplace-state={item.state}
                              onClick={() => setSelectedId(item.id)}
                              type="button"
                            >
                              <span>
                                <strong>{item.name}</strong>
                                <small>{item.publisher.name} · {item.version}</small>
                              </span>
                              <em data-tone={item.tone}>{item.blocked ? "blocked" : item.state}</em>
                            </button>
                          </li>
                        ))}
                      </ul>
                      <PackageDetail
                        actionError={actionError}
                        busyAction={busyAction}
                        item={selected}
                        onAction={action => void onLifecycleAction(action)}
                      />
                    </div>
                  </>
                )}
              </section>
            ) : tab === "applications" ? (
              <ApplicationsPanel
                applicationMessage={applicationMessage}
                busyApplicationId={busyApplicationId}
                error={applicationError}
                onApplicationAction={(action, item) => void onBundledApplicationAction(action, item)}
                onOpenApplication={onOpenBundledApplication}
                registry={applicationRegistry}
              />
            ) : (
              <section
                aria-labelledby="neyvia-marketplace-gates-tab"
                id="neyvia-marketplace-gates"
                role="tabpanel"
              >
                <div className="neyvia-marketplace-gate-heading">
                  <div>
                    <span className="neyvia-marketplace-kicker">Activation gate</span>
                    <h3>{view?.activationGateReady ? "Toolchain reports ready" : "Not ready"}</h3>
                  </div>
                  <span data-tone={view?.activationGateReady ? "good" : "blocked"}>
                    {view?.activationGateReady ? "ready" : "blocked"}
                  </span>
                </div>
                <p className="neyvia-marketplace-gate-note">
                  Tool readiness is necessary but never sufficient for activation. Publisher trust,
                  detached signature, SBOM, malware, compatibility, and staged transaction receipts
                  must still be verified for the exact package.
                </p>
                <ul className="neyvia-marketplace-tools">
                  {(view?.tools || []).map(tool => (
                    <li key={tool.name}>
                      <span aria-hidden="true" data-tone={tool.healthy ? "good" : "blocked"} />
                      <div><strong>{tool.name}</strong><p>{tool.status}</p></div>
                      <code>{tool.detail}</code>
                    </li>
                  ))}
                </ul>
                <div className="neyvia-marketplace-disclosure">
                  <strong>Lifecycle policy</strong>
                  <p>{view?.installDisclosure}</p>
                </div>
              </section>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
