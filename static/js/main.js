document.addEventListener("DOMContentLoaded", () => {
    // DOM Elements
    const thresholdInput = document.getElementById("threshold-input");
    const thresholdValue = document.getElementById("threshold-value");
    
    const greenhouseInput = document.getElementById("greenhouse-input");
    const leverInput = document.getElementById("lever-input");
    const locationInput = document.getElementById("location-input");
    const dryRunCheckbox = document.getElementById("dry-run-checkbox");
    const headlessCheckbox = document.getElementById("headless-checkbox");
    
    const runBotBtn = document.getElementById("run-bot-btn");
    const refreshBtn = document.getElementById("refresh-data-btn");
    const clearTerminalBtn = document.getElementById("clear-terminal-btn");
    
    const statusDot = document.getElementById("status-dot");
    const statusText = document.getElementById("status-text");
    
    const statTotal = document.getElementById("stat-total");
    const statSuccess = document.getElementById("stat-success");
    const statDry = document.getElementById("stat-dry");
    const statFail = document.getElementById("stat-fail");
    
    const applicationsTbody = document.getElementById("applications-tbody");
    const terminalBody = document.getElementById("terminal-body");
    const autoscrollChk = document.getElementById("autoscroll-chk");
    
    const modal = document.getElementById("screenshot-modal");
    const modalImg = document.getElementById("modal-img");
    const modalCaption = document.getElementById("modal-caption");
    const modalClose = document.getElementById("modal-close");
    
    // State Tracking
    let lastLogsCount = 0;
    let pollIntervalId = null;
    let isCurrentlyRunning = false;

    // Range slider feedback
    thresholdInput.addEventListener("input", (e) => {
        thresholdValue.textContent = `${e.target.value}/10`;
    });

    // Helper: Map status to premium badge CSS
    function getStatusBadge(status) {
        const s = status.toLowerCase();
        if (s.includes("success")) {
            return `<span class="badge badge-success"><i class="fa-solid fa-circle-check"></i> Success</span>`;
        } else if (s.includes("dry run")) {
            return `<span class="badge badge-dryrun"><i class="fa-solid fa-file-signature"></i> Dry Run</span>`;
        } else {
            return `<span class="badge badge-failure"><i class="fa-solid fa-triangle-exclamation"></i> ${status}</span>`;
        }
    }

    // Load Applications from Excel database
    async function loadApplications() {
        try {
            const res = await fetch("/api/applications");
            const data = await res.json();
            
            // Stats calculations
            let total = data.length;
            let success = 0;
            let dry = 0;
            let fail = 0;
            
            applicationsTbody.innerHTML = "";
            
            if (data.length === 0) {
                applicationsTbody.innerHTML = `<tr><td colspan="6" class="table-empty">No job applications logged yet.</td></tr>`;
                updateStatCounters(0, 0, 0, 0);
                return;
            }
            
            data.forEach(app => {
                const status = app["Status"] || "";
                if (status.toLowerCase().includes("success")) success++;
                else if (status.toLowerCase().includes("dry run")) dry++;
                else fail++;
                
                const row = document.createElement("tr");
                
                // Screenshot action button
                let actionBtn = "";
                if (app["Screenshot Path"]) {
                    actionBtn = `
                        <button class="btn-icon view-screenshot-btn" data-img="/screenshots/${app["Screenshot Path"]}" data-title="${app["Job Title"]} at ${app["Company"]}">
                            <i class="fa-solid fa-eye" title="View Screenshot"></i>
                        </button>
                    `;
                }
                
                // Add link button to the career URL
                const linkBtn = app["Career URL"] ? `
                    <a href="${app["Career URL"]}" target="_blank" class="btn-icon" style="color: var(--text-secondary);">
                        <i class="fa-solid fa-arrow-up-right-from-square" title="Open Job Listing"></i>
                    </a>
                ` : "";
                
                row.innerHTML = `
                    <td>${app["Timestamp"] || "N/A"}</td>
                    <td><strong>${app["Company"] || "N/A"}</strong></td>
                    <td>${app["Job Title"] || "N/A"}</td>
                    <td><code>${app["Role ID"] || "N/A"}</code></td>
                    <td>${getStatusBadge(status)}</td>
                    <td>
                        <div class="table-actions">
                            ${actionBtn}
                            ${linkBtn}
                        </div>
                    </td>
                `;
                applicationsTbody.appendChild(row);
            });
            
            updateStatCounters(total, success, dry, fail);
            
            // Add click events to newly generated view buttons
            document.querySelectorAll(".view-screenshot-btn").forEach(btn => {
                btn.addEventListener("click", () => {
                    openScreenshotModal(btn.getAttribute("data-img"), btn.getAttribute("data-title"));
                });
            });
            
        } catch (e) {
            console.error("Error loading applications:", e);
            applicationsTbody.innerHTML = `<tr><td colspan="6" class="table-empty text-danger"><i class="fa-solid fa-circle-exclamation"></i> Error loading application logs.</td></tr>`;
        }
    }

    // Stats Counter Animation
    function updateStatCounters(total, success, dry, fail) {
        animateValue(statTotal, parseInt(statTotal.textContent), total, 600);
        animateValue(statSuccess, parseInt(statSuccess.textContent), success, 600);
        animateValue(statDry, parseInt(statDry.textContent), dry, 600);
        animateValue(statFail, parseInt(statFail.textContent), fail, 600);
    }

    function animateValue(obj, start, end, duration) {
        if (start === end) {
            obj.textContent = end;
            return;
        }
        let startTimestamp = null;
        const step = (timestamp) => {
            if (!startTimestamp) startTimestamp = timestamp;
            const progress = Math.min((timestamp - startTimestamp) / duration, 1);
            obj.textContent = Math.floor(progress * (end - start) + start);
            if (progress < 1) {
                window.requestAnimationFrame(step);
            } else {
                obj.textContent = end;
            }
        };
        window.requestAnimationFrame(step);
    }

    // Poll logs & execution status
    async function checkStatus() {
        try {
            const res = await fetch("/api/status");
            const data = await res.json();
            
            isCurrentlyRunning = data.running;
            
            // Update UI status dot & text
            if (isCurrentlyRunning) {
                statusDot.className = "status-dot amber";
                statusText.textContent = "Running Pipeline...";
                runBotBtn.className = "btn-primary running";
                runBotBtn.disabled = true;
                runBotBtn.querySelector("span").textContent = "Bot Executing...";
                runBotBtn.querySelector("i").className = "fa-solid fa-spinner";
            } else {
                statusDot.className = "status-dot green";
                statusText.textContent = "System Idle";
                runBotBtn.className = "btn-primary";
                runBotBtn.disabled = false;
                runBotBtn.querySelector("span").textContent = "Run Application Bot";
                runBotBtn.querySelector("i").className = "fa-solid fa-play";
                
                // If bot just stopped running, stop polling and reload applications
                if (pollIntervalId) {
                    clearInterval(pollIntervalId);
                    pollIntervalId = null;
                    loadApplications(); // Refresh table logs!
                }
            }
            
            // Append new log lines to console
            const logs = data.logs || [];
            if (logs.length > lastLogsCount) {
                const newLogs = logs.slice(lastLogsCount);
                newLogs.forEach(line => {
                    const div = document.createElement("div");
                    div.className = "log-line";
                    
                    // Format log line highlighting key tokens
                    let text = line;
                    if (line.includes("ERROR") || line.includes("[FAILURE]")) {
                        div.classList.add("error");
                    } else if (line.includes("WARNING")) {
                        div.classList.add("warning");
                    } else if (line.includes("[SUCCESS]") || line.includes("successfully")) {
                        div.classList.add("success");
                    } else if (line.includes("Dry Run")) {
                        div.classList.add("warning");
                    }
                    
                    div.textContent = text;
                    terminalBody.appendChild(div);
                });
                
                lastLogsCount = logs.length;
                
                // Autoscroll terminal
                if (autoscrollChk.checked) {
                    terminalBody.scrollTop = terminalBody.scrollHeight;
                }
            }
            
        } catch (e) {
            console.error("Error checking status:", e);
        }
    }

    // Trigger Scraper Run
    async function triggerBotRun() {
        if (isCurrentlyRunning) return;
        
        // Prepare config payload
        const payload = {
            greenhouse: greenhouseInput.value,
            lever: leverInput.value,
            location: locationInput.value,
            dry_run: dryRunCheckbox.checked,
            headless: headlessCheckbox.checked,
            threshold: thresholdInput.value
        };
        
        // Log clean trigger statement in UI
        appendSystemLog("Initiating job bot automation process...");
        lastLogsCount = 0;
        
        try {
            const res = await fetch("/api/run", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });
            const data = await res.json();
            
            if (data.success) {
                appendSystemLog("Background pipeline started successfully! Initializing Playwright browser...");
                
                // Transition button to loading
                runBotBtn.className = "btn-primary running";
                runBotBtn.disabled = true;
                runBotBtn.querySelector("span").textContent = "Bot Executing...";
                runBotBtn.querySelector("i").className = "fa-solid fa-spinner";
                
                statusDot.className = "status-dot amber";
                statusText.textContent = "Running Pipeline...";
                
                // Start polling logs every 1.5 seconds
                if (pollIntervalId) clearInterval(pollIntervalId);
                pollIntervalId = setInterval(checkStatus, 1500);
            } else {
                appendSystemLog(`Error launching bot: ${data.message}`, "error");
            }
        } catch (e) {
            console.error("Error running bot:", e);
            appendSystemLog("Error contacting backend server.", "error");
        }
    }

    // Utility: Append local system logs directly to console
    function appendSystemLog(message, type = "muted") {
        const div = document.createElement("div");
        div.className = `log-line text-${type}`;
        const time = new Date().toLocaleTimeString();
        div.textContent = `[${time}] [System] ${message}`;
        terminalBody.appendChild(div);
        if (autoscrollChk.checked) {
            terminalBody.scrollTop = terminalBody.scrollHeight;
        }
    }

    // Screenshot Modal controls
    function openScreenshotModal(imgUrl, caption) {
        modal.style.display = "block";
        modalImg.src = imgUrl;
        modalCaption.textContent = caption;
    }
    
    modalClose.addEventListener("click", () => {
        modal.style.display = "none";
    });
    
    window.addEventListener("click", (e) => {
        if (e.target === modal) {
            modal.style.display = "none";
        }
    });

    // Toolbar Controls
    refreshBtn.addEventListener("click", () => {
        loadApplications();
        appendSystemLog("Manually refreshed application logs database.");
    });
    
    clearTerminalBtn.addEventListener("click", () => {
        terminalBody.innerHTML = "";
        lastLogsCount = 0;
        appendSystemLog("Console logs cleared.");
    });
    
    runBotBtn.addEventListener("click", triggerBotRun);

    // Initial Loading & Running Check
    loadApplications();
    checkStatus();
    
    // Check status periodically on page load in case a run is already active
    setInterval(() => {
        if (!isCurrentlyRunning) {
            // Keep status checked less frequently when idle
            checkStatus();
        }
    }, 5000);
});
