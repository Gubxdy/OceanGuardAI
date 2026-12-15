const fileInput = document.getElementById("fileInput");
const chooseFileBtn = document.getElementById("chooseFileBtn");
const dropZone = document.getElementById("dropZone");
const selectedFile = document.getElementById("selectedFile");
const previewImg = document.getElementById("previewImg");
const previewPlaceholder = document.getElementById("previewPlaceholder");
const analyzeBtn = document.getElementById("analyzeBtn");
const clearBtn = document.getElementById("clearBtn");
const progressBox = document.getElementById("progressBox");
const progressText = document.getElementById("progressText");
const alertBox = document.getElementById("alertBox");

let selectedImage = null;

chooseFileBtn.addEventListener("click", () => fileInput.click());
dropZone.addEventListener("click", (event) => {
    if (event.target !== chooseFileBtn) {
        fileInput.click();
    }
});

fileInput.addEventListener("change", () => {
    if (fileInput.files.length > 0) {
        handleSelectedFile(fileInput.files[0]);
    }
});

["dragenter", "dragover"].forEach((eventName) => {
    dropZone.addEventListener(eventName, (event) => {
        event.preventDefault();
        dropZone.classList.add("dragging");
    });
});

["dragleave", "drop"].forEach((eventName) => {
    dropZone.addEventListener(eventName, (event) => {
        event.preventDefault();
        dropZone.classList.remove("dragging");
    });
});

dropZone.addEventListener("drop", (event) => {
    const file = event.dataTransfer.files[0];
    if (file) {
        handleSelectedFile(file);
    }
});

function handleSelectedFile(file) {
    hideAlert();

    const allowedExtensions = [
        ".jpg",
        ".jpeg",
        ".png",
        ".bmp",
        ".tiff",
        ".webp",
    ];
    const extension = file.name.toLowerCase().slice(file.name.lastIndexOf("."));

    if (!allowedExtensions.includes(extension)) {
        showAlert("Choose a JPG, JPEG, PNG, BMP, TIFF or WebP image.");
        return;
    }

    if (file.size > 16 * 1024 * 1024) {
        showAlert("Image exceeds the 16 MB upload limit.");
        return;
    }

    selectedImage = file;
    const previewUrl = URL.createObjectURL(file);

    previewImg.src = previewUrl;
    previewImg.hidden = false;
    previewPlaceholder.hidden = true;
    selectedFile.hidden = false;
    selectedFile.textContent = `${file.name} (${formatFileSize(file.size)})`;
    analyzeBtn.disabled = false;
}

clearBtn.addEventListener("click", clearSelection);

function clearSelection() {
    selectedImage = null;
    fileInput.value = "";
    previewImg.removeAttribute("src");
    previewImg.hidden = true;
    previewPlaceholder.hidden = false;
    selectedFile.hidden = true;
    selectedFile.textContent = "";
    analyzeBtn.disabled = true;
    hideAlert();
}

analyzeBtn.addEventListener("click", async () => {
    if (!selectedImage) {
        showAlert("Select an image first.");
        return;
    }

    const formData = new FormData();
    formData.append("image", selectedImage);

    analyzeBtn.disabled = true;
    progressBox.hidden = false;
    progressText.textContent = "Processing image...";

    try {
        const response = await fetch("/api/analyze", {
            method: "POST",
            body: formData,
        });
        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Image analysis failed.");
        }

        displayResults(result);
    } catch (error) {
        showAlert(error.message);
    } finally {
        progressBox.hidden = true;
        analyzeBtn.disabled = false;
    }
});

function formatFileSize(size) {
    if (size < 1024 * 1024) {
        return `${(size / 1024).toFixed(1)} KB`;
    }
    return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

function showAlert(message) {
    alertBox.textContent = message;
    alertBox.hidden = false;
    alertBox.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function hideAlert() {
    alertBox.hidden = true;
    alertBox.textContent = "";
}

function showPage(pageName) {
    document.querySelectorAll(".page").forEach((page) => {
        page.classList.remove("active");
    });

    document.querySelectorAll(".nav-tab").forEach((tab) => {
        tab.classList.toggle("active", tab.dataset.page === pageName);
    });

    const page = document.getElementById(`page-${pageName}`);
    if (page) {
        page.classList.add("active");
    }

    if (pageName === "dashboard") {
        loadStats();
    } else if (pageName === "history") {
        loadHistory();
    }
}

function displayResults(result) {
    document.getElementById("resultsSection").hidden = false;
    document.getElementById("pollutionType").textContent = result.pollution_type;
    document.getElementById("pollutionLevel").textContent = `Level: ${result.pollution_level}`;
    document.getElementById("confidenceStat").textContent = `${(result.screening_confidence ?? result.confidence).toFixed(1)}%`;
    document.getElementById("severityStat").textContent = `${result.severity_score}/100`;
    document.getElementById("severityFill").style.width = `${result.severity_score}%`;

    const scoreBars = document.getElementById("scoreBars");
    scoreBars.replaceChildren();

    Object.entries(result.all_scores).forEach(([label, score]) => {
        const row = document.createElement("div");
        row.className = "score-row";

        const name = document.createElement("span");
        name.textContent = label;

        const track = document.createElement("div");
        track.className = "score-track";
        const fill = document.createElement("span");
        fill.style.width = `${Math.max(0, Math.min(100, score))}%`;
        track.appendChild(fill);

        const value = document.createElement("strong");
        value.textContent = `${score.toFixed(1)}%`;

        row.append(name, track, value);
        scoreBars.appendChild(row);
    });

    const heatmapGrid = document.getElementById("heatmapGrid");
    heatmapGrid.replaceChildren();

    result.region_analysis.forEach((region) => {
        const cell = document.createElement("div");
        cell.className = "heat-cell";
        cell.textContent = region.risk_score;
        cell.title = `Region ${region.row + 1}-${region.col + 1}`;
        heatmapGrid.appendChild(cell);
    });

    const recList = document.getElementById("recList");
    recList.replaceChildren();
    result.recommendations.forEach((recommendation) => {
        const item = document.createElement("li");
        item.textContent = recommendation;
        recList.appendChild(item);
    });

    const colorAnalysis = document.getElementById("colorAnalysis");
    colorAnalysis.replaceChildren();

    const meanRgb = result.color_analysis.mean_rgb;
    const featureItems = [
        ["Red", meanRgb[0]],
        ["Green", meanRgb[1]],
        ["Blue", meanRgb[2]],
        ["Brightness", result.color_analysis.brightness],
        ["Contrast", result.color_analysis.contrast],
    ];

    featureItems.forEach(([label, value]) => {
        const item = document.createElement("div");
        item.className = "feature-item";

        const strong = document.createElement("strong");
        strong.textContent = typeof value === "number" ? value.toFixed(1) : value;

        const caption = document.createElement("span");
        caption.textContent = label;

        item.append(strong, caption);
        colorAnalysis.appendChild(item);
    });

    document.getElementById("reportMeta").textContent =
        `Saved record ${result.id} at ${new Date(result.upload_time).toLocaleString()}`;

    document.getElementById("resultsSection").scrollIntoView({ behavior: "smooth" });
}

async function loadStats() {
    try {
        const response = await fetch("/api/stats");
        if (!response.ok) {
            throw new Error("Could not load dashboard statistics.");
        }

        const stats = await response.json();
        document.getElementById("stat-total").textContent = stats.total_analyses;
        document.getElementById("stat-oil").textContent = stats.oil_spills;
        document.getElementById("stat-plastic").textContent = stats.plastic_debris;
        document.getElementById("stat-high").textContent = stats.high_severity;
        document.getElementById("stat-coral").textContent = stats.coral_bleaching;
        document.getElementById("stat-algal").textContent = stats.algal_blooms;
        document.getElementById("stat-clear").textContent = stats.clear_water;
        document.getElementById("stat-micro").textContent = stats.microplastics;
    } catch (error) {
        showAlert(error.message);
    }
}

async function loadHistory() {
    const historyList = document.getElementByById("historyList");

    try {
        const response = await fetch("/api/history");
        if (!response.ok) {
            throw new Error("Could not load analysis history.");
        }

        const records = await response.json();
        historyList.replaceChildren();

        if (records.length === 0) {
            historyList.innerHTML = '<p class="muted">No saved analyses yet.</p>';
            return;
        }

        records.forEach((record) => {
            const item = document.createElement("article");
            item.className = "history-item";

            const details = document.createElement("div");
            details.innerHTML = `<strong>${escapeHtml(record.original_name)}</strong><br><span class="muted">${escapeHtml(record.pollution_type)} · ${escapeHtml(record.pollution_level)}</span>`;

            const date = document.createElement("time");
            date.className = "muted";
            date.textContent = new Date(record.upload_time).toLocaleString();

            item.append(details, date);
            historyList.appendChild(item);
        });
    } catch (error) {
        showAlert(error.message);
    }
}

function escapeHtml(value) {
    const element = document.createElement("span");
    element.textContent = value;
    return element.innerHTML;
}

document.getElementById("copyReportBtn").addEventListener("click", async () => {
    const report = document.getElementById("resultsSection").innerText;

    try {
        await navigator.clipboard.writeText(report);
        showAlert("Analysis report copied.");
    } catch (error) {
        showAlert("Could not copy the report.");
    }
});

window.showPage = showPage;
window.loadStats = loadStats;
window.loadHistory = loadHistory;
