document.addEventListener("DOMContentLoaded", () => {
  // Set the minimum date for new appointments to today.
  const dateInput = document.querySelector('input[name="appointment_date"]');
  if (dateInput) {
    const today = new Date();
    const localDate = new Date(today.getTime() - today.getTimezoneOffset() * 60000)
      .toISOString().slice(0, 10);
    dateInput.min = localDate;
  }
});
