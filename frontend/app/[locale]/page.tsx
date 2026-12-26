import { notFound } from "next/navigation";
import Desk from "./desk";

export default async function Page({params}:{params:Promise<{locale:string}>}) {
  if ((await params).locale !== "en") notFound();
  return <Desk />;
}
