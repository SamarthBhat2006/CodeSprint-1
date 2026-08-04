// Centralized client-side scripts for the Examination Allocation System

// Immediate theme application to prevent FOUC
const currentTheme = localStorage.getItem("theme") || "dark";
document.documentElement.setAttribute("data-theme", currentTheme);

document.addEventListener("DOMContentLoaded", () => {
    console.log("[Index System] Initialized successfully under blueprint specifications.");
    
    // Theme toggle buttons click handler
    const themeToggles = document.querySelectorAll("#theme-toggle");
    themeToggles.forEach(toggle => {
        toggle.addEventListener("click", (e) => {
            e.preventDefault();
            const activeTheme = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
            document.documentElement.setAttribute("data-theme", activeTheme);
            localStorage.setItem("theme", activeTheme);
        });
    });
    
    // Auto-dismiss Flash Alerts after 5 seconds
    const alerts = document.querySelectorAll(".alert");
    alerts.forEach(alert => {
        setTimeout(() => {
            // Check if Bootstrap class close is available
            const closeBtn = alert.querySelector(".btn-close");
            if (closeBtn) {
                closeBtn.click();
            }
        }, 5000);
    });

    // Wireframe table quick filtering (Search bar functionality)
    const searchInputs = document.querySelectorAll("[data-search-table]");
    searchInputs.forEach(input => {
        input.addEventListener("input", (e) => {
            const query = e.target.value.toLowerCase();
            const targetTableId = e.target.getAttribute("data-search-table");
            const table = document.getElementById(targetTableId);
            if (!table) return;

            const rows = table.querySelectorAll("tbody tr");
            rows.forEach(row => {
                const text = row.textContent.toLowerCase();
                if (text.includes(query)) {
                    row.style.display = "";
                } else {
                    row.style.display = "none";
                }
            });
        });
    });
});

