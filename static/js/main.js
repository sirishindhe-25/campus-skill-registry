document.addEventListener("DOMContentLoaded", () => {
  const addButton = document.getElementById("addSkill");
  const input = document.getElementById("newSkill");
  const picker = document.querySelector(".skill-picker");
  if (addButton && input && picker) {
    addButton.addEventListener("click", () => {
      const value = input.value.trim();
      if (!value) return;
      const exists = [...picker.querySelectorAll('input[name="skills"]')]
        .some(el => el.value.toLowerCase() === value.toLowerCase());
      if (exists) { input.value = ""; return; }
      const label = document.createElement("label");
      label.className = "skill-option";
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox"; checkbox.name = "skills";
      checkbox.value = value; checkbox.checked = true;
      label.append(checkbox, document.createTextNode(" " + value));
      picker.appendChild(label); input.value = "";
    });
  }
});
