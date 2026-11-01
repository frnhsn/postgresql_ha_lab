from pathlib import Path
import unittest


PROJECT = Path(__file__).resolve().parents[1]
EXPECTED_IMAGE = (
    "https://cloud-images.ubuntu.com/releases/noble/release-20261017/"
    "ubuntu-24.04-server-cloudimg-amd64.img"
)
TERRAFORM_ROOT = PROJECT / "terraform"


class TerraformImagePlanTests(unittest.TestCase):
    def test_libvirt_configuration_is_in_the_repository_terraform_root(self):
        self.assertTrue((TERRAFORM_ROOT / "main.tf").is_file(), "libvirt Terraform root should be terraform/")

    def test_vm_disks_overlay_the_pinned_canonical_image(self):
        main = (TERRAFORM_ROOT / "main.tf").read_text()
        self.assertIn(f'default     = "{EXPECTED_IMAGE}"', (TERRAFORM_ROOT / "variables.tf").read_text())
        self.assertIn('resource "libvirt_volume" "ubuntu_base"', main)
        self.assertIn("create = { content = { url = var.ubuntu_image } }", main)
        self.assertIn("capacity = 10 * 1024 * 1024 * 1024", main)


if __name__ == "__main__":
    unittest.main()
