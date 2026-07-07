export function createWorkspaceFlow() {
  function showWorkspace() {
    document.getElementById("dashboardShell").hidden = true;
    document.getElementById("workspaceShell").hidden = false;
  }

  return { showWorkspace };
}
