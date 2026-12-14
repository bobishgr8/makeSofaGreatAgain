export type FurniturePhoto = {
  url: string;
  isPrimary: boolean;
  // Which of the category's photos it is (common/donationSpec.ts photoSlots),
  // e.g. "front". Absent on listings from before the photo slots.
  slot?: string;
};
