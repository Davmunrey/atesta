import { ContactPage } from "@/components/public/contact-page";
import { pageMetadata } from "@/lib/page-metadata";

export const metadata = pageMetadata("/contacto");

export default function Contacto() {
  return <ContactPage />;
}
