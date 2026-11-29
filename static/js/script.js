document.addEventListener("DOMContentLoaded", () => {
  // Set the minimum date for new appointments to today.
  const dateInput = document.querySelector('input[name="appointment_date"]');
  if (dateInput) {
    const today = new Date();
    const localDate = new Date(today.getTime() - today.getTimezoneOffset() * 60000)
      .toISOString().slice(0, 10);
    dateInput.min = localDate;
  }
    // Admin profile photo upload
  const adminPhotoInput = document.getElementById("adminPhotoInput");
  const adminPhotoForm = document.getElementById("adminPhotoForm");
  const adminProfilePreview = document.getElementById("adminProfilePreview");
  const adminAvatarLetter = document.getElementById("adminAvatarLetter");

  if (adminPhotoInput && adminPhotoForm) {
    adminPhotoInput.addEventListener("change", () => {
      const file = adminPhotoInput.files[0];

      if (!file) return;

      const allowedTypes = ["image/jpeg", "image/png", "image/webp"];

      if (!allowedTypes.includes(file.type)) {
        alert("Please select a JPG, PNG or WEBP image.");
        adminPhotoInput.value = "";
        return;
      }

      if (file.size > 2 * 1024 * 1024) {
        alert("Image size must be less than 2 MB.");
        adminPhotoInput.value = "";
        return;
      }

      if (adminProfilePreview) {
        adminProfilePreview.src = URL.createObjectURL(file);
        adminProfilePreview.hidden = false;
      }

      if (adminAvatarLetter) {
        adminAvatarLetter.hidden = true;
      }

      adminPhotoForm.submit();
    });
  }
});
