import React from "react";
import { createRoot } from "react-dom/client";
import AssetGrid from "../../src/ui/AssetGrid";
import UploadBar from "../../src/ui/UploadBar";
import Sidebar from "../../src/ui/Sidebar";
import ProjectCandidatePicker from "../../src/ui/ProjectCandidatePicker";
import { CapabilityProvider } from "../../src/lib/CapabilityContext";
import { setSessionCsrfToken } from "../../src/lib/auth";
import "../../src/index.css";

setSessionCsrfToken("synthetic-project-csrf");
function Fixture() {
  const [picker, setPicker] = React.useState(false);
  const [version, setVersion] = React.useState(0);
  const [selected, setSelected] = React.useState<string | null>(null);
  const params = new URLSearchParams(location.search);
  if (params.has("sidebar")) {
    const role = params.has("viewer") ? "viewer" : "member";
    return <CapabilityProvider role={role}><main className="h-screen">
      <Sidebar role={role} selectedId={selected} onSelect={setSelected} foldersVersion={version}
        onFoldersChanged={() => setVersion(v => v + 1)} />
    </main></CapabilityProvider>;
  }
  const library = new URLSearchParams(location.search).has("library");
  return <CapabilityProvider role="administrator"><main className="p-4">
    <button onClick={() => setPicker(true)}>Add existing items</button>
    {library && location.search.includes("automatic") && <UploadBar onUploaded={() => {}} />}
    <AssetGrid key={version} projectId={library ? undefined : "project-a"} projectName="Drone project" theme="dark"
      onSelectFolder={() => {}} previewSettings={{mode: params.has("disabled") ? "disabled" : params.has("automatic") ? "automatic" : "on-demand"}}
      onMembershipChanged={() => setVersion(value => value + 1)} />
    {picker && <ProjectCandidatePicker projectId="project-a" onClose={() => setPicker(false)} onAdded={() => setVersion(value => value + 1)} />}
  </main></CapabilityProvider>;
}
createRoot(document.getElementById("root")!).render(<Fixture />);
