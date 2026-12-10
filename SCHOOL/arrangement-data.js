"use strict";

// Fictional recurring arrangements. The stage belongs to the arrangement, separately from any trip status.
// Weekdays use stable keys. Dates use YYYY-MM-DD, times use HH:mm, and prices are in SGD.
const SchoolArrangements = [
  {
    "id": "U-101",
    "stage": "upcoming",
    "weekdays": [
      "mon",
      "tue",
      "wed",
      "thu",
      "fri"
    ],
    "category": "To school",
    "name": "Cedarbridge Academy",
    "nameDetails": "Cedarbridge Academy (AM)",
    "time": "07:10",
    "details": {
      "pickup": "14 Lantern Walk, Lobby B",
      "dropoff": "Cedarbridge Academy, Gate 2",
      "vehicle": "13-seat minibus",
      "instructions": "Use the sheltered pickup lane."
    },
    "startDate": "2027-01-04",
    "endDate": "2027-03-12",
    "pax": 8,
    "remarks": "Confirm gate access with dispatch before the first pickup.",
    "importantRemark": true,
    "driverPayout": 62,
    "merchantPrice": 88,
    "driver": null,
    "driverDetails": ""
  },
  {
    "id": "U-102",
    "stage": "upcoming",
    "weekdays": [
      "mon",
      "wed",
      "fri"
    ],
    "category": "From school",
    "name": "Maple Grove School",
    "nameDetails": "Maple Grove School (PM)",
    "time": "14:40",
    "details": {
      "pickup": "Maple Grove School, Gate 3",
      "dropoff": "82 Juniper Terrace, Drop-off Bay",
      "vehicle": "7-seat van",
      "instructions": "Wait at the signed bus bay."
    },
    "startDate": "2027-01-06",
    "endDate": "2027-03-12",
    "pax": 4,
    "remarks": "",
    "importantRemark": false,
    "driverPayout": 43.5,
    "merchantPrice": 65,
    "driver": "Nico Alder",
    "driverDetails": "Demo driver reference DR-102. Vehicle VAN-07."
  },
  {
    "id": "U-103",
    "stage": "upcoming",
    "weekdays": [
      "tue",
      "thu"
    ],
    "category": "Activity shuttle",
    "name": "Brightwater School",
    "nameDetails": "Brightwater Robotics Club",
    "time": "16:10",
    "details": {
      "pickup": "Brightwater School, West Lobby",
      "dropoff": "Horizon Annex, Level 1",
      "vehicle": "13-seat minibus",
      "instructions": "Pickup after the club coordinator releases the group."
    },
    "startDate": "2027-01-12",
    "endDate": "2027-03-11",
    "pax": 10,
    "remarks": "",
    "importantRemark": false,
    "driverPayout": 68,
    "merchantPrice": 96,
    "driver": "Indigo Vale",
    "driverDetails": "Demo driver reference DR-101. Vehicle BUS-03."
  },
  {
    "id": "U-104",
    "stage": "upcoming",
    "weekdays": [
      "mon",
      "tue",
      "wed",
      "thu",
      "fri"
    ],
    "category": "To school",
    "name": "Hillside Learning Centre",
    "nameDetails": "Hillside Learning Centre (AM)",
    "time": "07:25",
    "details": {
      "pickup": "11 Copper Fern Lane, Block C",
      "dropoff": "Hillside Learning Centre, Main Entrance",
      "vehicle": "7-seat van",
      "instructions": "Use the visitor drop-off lane."
    },
    "startDate": "2027-01-04",
    "endDate": null,
    "pax": 3,
    "remarks": "Check the term start with the school office.",
    "importantRemark": false,
    "driverPayout": 44,
    "merchantPrice": 61,
    "driver": null,
    "driverDetails": ""
  },
  {
    "id": "U-105",
    "stage": "upcoming",
    "weekdays": [
      "fri"
    ],
    "category": "Activity shuttle",
    "name": "Westmere Academy",
    "nameDetails": "Westmere Swim Programme",
    "time": "15:30",
    "details": {
      "pickup": "Westmere Academy, Gate 1",
      "dropoff": "Willow Sports Centre, Entrance A",
      "vehicle": "23-seat bus",
      "instructions": "Allow time for equipment loading."
    },
    "startDate": "2027-01-08",
    "endDate": "2027-02-26",
    "pax": 16,
    "remarks": "The sports centre has a separate bus entrance.",
    "importantRemark": true,
    "driverPayout": 105,
    "merchantPrice": 143,
    "driver": "Casey Wren",
    "driverDetails": "Demo driver reference DR-103. Vehicle BUS-12."
  },
  {
    "id": "U-106",
    "stage": "upcoming",
    "weekdays": [
      "mon",
      "thu"
    ],
    "category": "From school",
    "name": "Fernwatch School",
    "nameDetails": "Fernwatch School (PM)",
    "time": "15:15",
    "details": {
      "pickup": "Fernwatch School, South Gate",
      "dropoff": "26 Orchard Fern Court, Lobby A",
      "vehicle": "7-seat van",
      "instructions": "Use the lower-level driveway."
    },
    "startDate": "2027-01-07",
    "endDate": "2027-03-11",
    "pax": 5,
    "remarks": "",
    "importantRemark": false,
    "driverPayout": 47,
    "merchantPrice": 67,
    "driver": "Nico Alder",
    "driverDetails": "Demo driver reference DR-102. Vehicle VAN-07."
  },
  {
    "id": "U-107",
    "stage": "upcoming",
    "weekdays": [
      "sat"
    ],
    "category": "Activity shuttle",
    "name": "Willowbank School",
    "nameDetails": "Willowbank Weekend Programme",
    "time": "09:00",
    "details": {
      "pickup": "Willowbank School, Front Gate",
      "dropoff": "Aster Arts Hall, Bus Bay",
      "vehicle": "13-seat minibus",
      "instructions": "Meet the group at reception."
    },
    "startDate": "2027-01-09",
    "endDate": "2027-03-13",
    "pax": 9,
    "remarks": "",
    "importantRemark": false,
    "driverPayout": 72,
    "merchantPrice": 104,
    "driver": null,
    "driverDetails": ""
  },
  {
    "id": "O-101",
    "stage": "ongoing",
    "weekdays": [
      "mon",
      "tue",
      "wed",
      "thu",
      "fri"
    ],
    "category": "To school",
    "name": "Cedarbridge Academy",
    "nameDetails": "Cedarbridge Academy (AM)",
    "time": "07:15",
    "details": {
      "pickup": "16 Paperbark Rise, Lobby A",
      "dropoff": "Cedarbridge Academy, Gate 1",
      "vehicle": "13-seat minibus",
      "instructions": "Pickup from the covered driveway."
    },
    "startDate": "2026-11-02",
    "endDate": "2026-12-18",
    "pax": 7,
    "remarks": "Wait for the school escort before releasing the group.",
    "importantRemark": true,
    "driverPayout": 58,
    "merchantPrice": 82,
    "driver": "Indigo Vale",
    "driverDetails": "Demo driver reference DR-101. Vehicle BUS-03."
  },
  {
    "id": "O-102",
    "stage": "ongoing",
    "weekdays": [
      "mon",
      "tue",
      "wed",
      "thu",
      "fri"
    ],
    "category": "From school",
    "name": "Cedarbridge Academy",
    "nameDetails": "Cedarbridge Academy (PM)",
    "time": "14:50",
    "details": {
      "pickup": "Cedarbridge Academy, Gate 1",
      "dropoff": "16 Paperbark Rise, Lobby A",
      "vehicle": "13-seat minibus",
      "instructions": "Line up at the second bus bay."
    },
    "startDate": "2026-11-02",
    "endDate": "2026-12-18",
    "pax": 7,
    "remarks": "",
    "importantRemark": false,
    "driverPayout": 58,
    "merchantPrice": 82,
    "driver": "Indigo Vale",
    "driverDetails": "Demo driver reference DR-101. Vehicle BUS-03."
  },
  {
    "id": "O-103",
    "stage": "ongoing",
    "weekdays": [
      "mon",
      "wed",
      "fri"
    ],
    "category": "From school",
    "name": "Maple Grove School",
    "nameDetails": "Maple Grove School (PM)",
    "time": "15:30",
    "details": {
      "pickup": "Maple Grove School, Gate 2",
      "dropoff": "44 Orchard Fern Court, Lobby B",
      "vehicle": "7-seat van",
      "instructions": "Collect from the covered seating area."
    },
    "startDate": "2026-11-16",
    "endDate": "2027-03-12",
    "pax": 4,
    "remarks": "",
    "importantRemark": false,
    "driverPayout": 37.5,
    "merchantPrice": 55,
    "driver": "Nico Alder",
    "driverDetails": "Demo driver reference DR-102. Vehicle VAN-07."
  },
  {
    "id": "O-104",
    "stage": "ongoing",
    "weekdays": [
      "tue",
      "thu"
    ],
    "category": "Activity shuttle",
    "name": "Brightwater School",
    "nameDetails": "Brightwater Sports Club",
    "time": "16:40",
    "details": {
      "pickup": "Brightwater School, East Lobby",
      "dropoff": "Willow Sports Centre, Entrance B",
      "vehicle": "23-seat bus",
      "instructions": "Report to the supervisor at the green shelter."
    },
    "startDate": "2026-11-19",
    "endDate": "2027-03-11",
    "pax": 14,
    "remarks": "Dispatch is arranging cover for this route.",
    "importantRemark": true,
    "driverPayout": 96,
    "merchantPrice": 138,
    "driver": null,
    "driverDetails": ""
  },
  {
    "id": "O-105",
    "stage": "ongoing",
    "weekdays": [
      "mon",
      "tue",
      "wed",
      "thu",
      "fri"
    ],
    "category": "To school",
    "name": "Hillside Learning Centre",
    "nameDetails": "Hillside Learning Centre (AM)",
    "time": "07:35",
    "details": {
      "pickup": "9 Silver Fern Place, West Lobby",
      "dropoff": "Hillside Learning Centre, Main Entrance",
      "vehicle": "7-seat van",
      "instructions": "Use the visitor lane for drop-off."
    },
    "startDate": "2026-11-09",
    "endDate": null,
    "pax": 5,
    "remarks": "",
    "importantRemark": false,
    "driverPayout": 43,
    "merchantPrice": 63,
    "driver": "Casey Wren",
    "driverDetails": "Demo driver reference DR-103. Vehicle VAN-12."
  },
  {
    "id": "O-106",
    "stage": "ongoing",
    "weekdays": [
      "wed"
    ],
    "category": "Activity shuttle",
    "name": "Fernwatch School",
    "nameDetails": "Fernwatch Arts Shuttle",
    "time": "13:20",
    "details": {
      "pickup": "Fernwatch School, Gate 1",
      "dropoff": "Aster Arts Hall, Bus Bay",
      "vehicle": "13-seat minibus",
      "instructions": "Load equipment in the rear compartment."
    },
    "startDate": "2026-11-25",
    "endDate": "2027-03-10",
    "pax": 10,
    "remarks": "",
    "importantRemark": false,
    "driverPayout": 65,
    "merchantPrice": 90,
    "driver": "Casey Wren",
    "driverDetails": "Demo driver reference DR-103. Vehicle VAN-12."
  },
  {
    "id": "O-107",
    "stage": "ongoing",
    "weekdays": [
      "mon",
      "fri"
    ],
    "category": "To school",
    "name": "Westmere Academy",
    "nameDetails": "Westmere Academy (AM)",
    "time": "08:00",
    "details": {
      "pickup": "7 Lantern Walk, East Drive",
      "dropoff": "Westmere Academy, Gate 3",
      "vehicle": "7-seat van",
      "instructions": "Wait on the inside lane at pickup."
    },
    "startDate": "2026-11-09",
    "endDate": "2027-01-29",
    "pax": 3,
    "remarks": "",
    "importantRemark": false,
    "driverPayout": 39,
    "merchantPrice": 59,
    "driver": "Nico Alder",
    "driverDetails": "Demo driver reference DR-102. Vehicle VAN-07."
  },
  {
    "id": "O-108",
    "stage": "ongoing",
    "weekdays": [
      "tue",
      "thu"
    ],
    "category": "From school",
    "name": "Willowbank School",
    "nameDetails": "Willowbank School (PM)",
    "time": "15:15",
    "details": {
      "pickup": "Willowbank School, Rear Gate",
      "dropoff": "32 Copper Fern Lane, Lobby B",
      "vehicle": "13-seat minibus",
      "instructions": "Collect from the sheltered waiting area."
    },
    "startDate": "2026-11-10",
    "endDate": "2027-03-11",
    "pax": 8,
    "remarks": "Use the rear gate during the lobby refurbishment.",
    "importantRemark": true,
    "driverPayout": 57,
    "merchantPrice": 81,
    "driver": "Indigo Vale",
    "driverDetails": "Demo driver reference DR-101. Vehicle BUS-03."
  }
];
