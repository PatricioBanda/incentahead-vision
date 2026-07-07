export function createWorkbookUploadFlow(ctx) {
  const IMPORT_API = "http://127.0.0.1:8876/api/import-workbook";

  function handleWorkbookPicked(event) {
    const file = event.target.files?.[0] || null;
    ctx.setPendingUploadFile(file);
    ctx.updateUploadButtonState();
    if (!file) {
      ctx.showUploadMessage("Upload another Excel workbook to add it as a selectable company.");
      return;
    }
    ctx.showUploadMessage(`${file.name} selected. Click 'Add To Dashboard' to import it.`);
  }

  async function confirmWorkbookUpload() {
    const file = ctx.getPendingUploadFile();
    if (!file) {
      ctx.showUploadMessage("Choose an Excel workbook first.", "error");
      return;
    }

    ctx.showUploadMessage(`Sending ${file.name} to the Python parser...`);
    try {
      const body = await file.arrayBuffer();
      const response = await fetch(IMPORT_API, {
        method: "POST",
        headers: {
          "Content-Type": "application/octet-stream",
          "X-Filename": file.name,
        },
        body,
      });
      const payload = await response.json();
      if (!response.ok || !payload?.ok || !payload?.dataset) {
        throw new Error(payload?.error || "Python parser failed to import the workbook.");
      }

      const dataset = payload.dataset;
      const existingKey = ctx.findDatasetKeyByBeneficiary(dataset.project?.beneficiary);

      if (existingKey) {
        dataset.key = existingKey;
        ctx.getDashboardPayload().datasets[existingKey] = dataset;
        ctx.setCurrentKey(existingKey);
      } else {
        ctx.getDashboardPayload().datasets[dataset.key] = dataset;
        ctx.setCurrentKey(dataset.key);
      }

      ctx.populateDatasetSelect();
      ctx.showUploadMessage(
        existingKey
          ? `${file.name} updated the existing company in the dashboard.`
          : `${file.name} added to the dashboard selector.`,
        "success",
      );
      ctx.setLastUploadTime(file.name);
    } catch (error) {
      ctx.showUploadMessage(
        `Could not import ${file.name}: ${error.message}. Start the local Python bridge with 'py .\\web_dashboard\\local_dashboard_server.py' and try again.`,
        "error",
      );
    } finally {
      ctx.setPendingUploadFile(null);
      document.getElementById("workbookUpload").value = "";
      ctx.updateUploadButtonState();
    }
  }

  return {
    handleWorkbookPicked,
    confirmWorkbookUpload,
  };
}
