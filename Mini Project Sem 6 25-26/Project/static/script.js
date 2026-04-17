document.addEventListener("DOMContentLoaded", () => {
  let goalCount = 0;
  const maxGoals = 3;

  const goalsContainer = document.getElementById("goalsContainer");
  const addGoalBtn = document.getElementById("addGoal");
  const form = document.getElementById("goalForm");

  addGoalBtn.addEventListener("click", () => {
    if (goalCount >= maxGoals) {
      alert("Maximum 3 goals allowed");
      return;
    }

    goalCount++;

    const div = document.createElement("div");
    div.className = "goal";
    div.innerHTML = `
      <label>Goal Name</label>
      <input class="goalName" name="goalName[]">

      <label>Category</label>
      <select class="category" name="category[]">
        <option>Wealth</option>
        <option>Education</option>
        <option>Travel</option>
        <option>Emergency</option>
        <option>Real Estate</option>
      </select>

      <label>Priority</label>
      <select class="priority" name="priority[]">
        <option>High</option>
        <option>Medium</option>
        <option>Low</option>
      </select>
    `;
    goalsContainer.appendChild(div);
  });

  // IMPORTANT:
  // We DO NOT block form submission anymore.
  // Browser will naturally POST to Flask.

});
