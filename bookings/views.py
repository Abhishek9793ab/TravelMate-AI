from io import BytesIO
from xml.sax.saxutils import escape

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST

from .models import Booking
from .forms import BookingForm, PassengerForm
from railway.services import fare as fare_service


def _journey_extras(source):
    """Hidden values carried from the search page into the booking form."""
    return {
        "distance_km": (source.get("distance_km") or "").strip(),
        "train_type": (source.get("train_type") or "").strip(),
    }


def _fare_for_booking(booking, passenger_count, extras):
    """Total fare for all passengers (live fare if possible, else estimate)."""
    result = fare_service.get_fare(
        booking.train_number, booking.source_code, booking.destination_code,
        booking.journey_date.isoformat(), booking.travel_class, booking.quota,
        distance_km=extras.get("distance_km"),
        train_type=extras.get("train_type", ""),
        train_name=booking.train_name,
    )
    if result["amount"] is None:
        return None, result["source"]
    return result["amount"] * passenger_count, result["source"]


@login_required
def manual_booking(request):
    """Train search lives on the railway search page."""
    return redirect("railway:search")


@login_required
def booking_create(request):
    """Create a TravelMate booking record for the selected train."""

    if request.method == "POST":
        booking_form = BookingForm(request.POST)

        try:
            passenger_count = int(request.POST.get("total_passengers", 1))
        except (TypeError, ValueError):
            passenger_count = 1

        passenger_count = max(1, min(6, passenger_count))

        passenger_forms = [
            PassengerForm(
                request.POST,
                prefix=f"passenger_{index}"
            )
            for index in range(passenger_count)
        ]

        # Validate every passenger form.
        passengers_valid = True
        for form in passenger_forms:
            if not form.is_valid():
                passengers_valid = False

        if booking_form.is_valid() and passengers_valid:
            with transaction.atomic():
                booking = booking_form.save(commit=False)
                booking.user = request.user
                booking.booking_status = Booking.BookingStatus.DRAFT
                fare_total, fare_source = _fare_for_booking(
                    booking, passenger_count, _journey_extras(request.POST)
                )
                booking.total_fare = fare_total
                if fare_total is not None and fare_source != "railradar":
                    booking.remarks = "Fare is an approximate estimate."
                booking.save()

                for form in passenger_forms:
                    passenger = form.save(commit=False)
                    passenger.booking = booking
                    passenger.save()

            messages.success(
                request,
                "Booking details saved successfully. "
                "This is a TravelMate record, not an IRCTC ticket."
            )
            return redirect(
                "bookings:detail",
                booking_id=booking.id
            )

        messages.error(
            request,
            "Please check the highlighted errors and try again."
        )

    else:
        allowed_fields = {
            "train_number",
            "train_name",
            "source_code",
            "source_name",
            "destination_code",
            "destination_name",
            "journey_date",
            "travel_class",
            "quota",
        }

        initial = {
            field: request.GET.get(field, "")
            for field in allowed_fields
            if request.GET.get(field)
        }

        booking_form = BookingForm(initial=initial)
        passenger_count = 1

        passenger_forms = [
            PassengerForm(prefix="passenger_0")
        ]

    # Selected journey information should not need to be entered again.
    readonly_fields = [
        "train_number",
        "train_name",
        "source_code",
        "source_name",
        "destination_code",
        "destination_name",
        "journey_date",
    ]

    for field_name in readonly_fields:
        if field_name in booking_form.fields:
            booking_form.fields[field_name].widget.attrs["readonly"] = True

    empty_passenger_form = PassengerForm(
        prefix="passenger___INDEX__"
    )

    return render(
        request,
        "bookings/booking_form.html",
        {
            "booking_form": booking_form,
            "passenger_forms": passenger_forms,
            "passenger_count": passenger_count,
            "empty_passenger_form": empty_passenger_form,
            "extras": _journey_extras(
                request.POST if request.method == "POST" else request.GET
            ),
        }
    )


@login_required
def booking_history(request):
    bookings = (
        Booking.objects
        .filter(user=request.user)
        .prefetch_related("passengers")
        .order_by("-created_at")
    )

    return render(
        request,
        "bookings/booking_history.html",
        {"bookings": bookings}
    )


@login_required
def booking_detail(request, booking_id):
    booking = get_object_or_404(
        Booking.objects.prefetch_related("passengers"),
        id=booking_id,
        user=request.user
    )

    return render(
        request,
        "bookings/booking_detail.html",
        {"booking": booking}
    )


@login_required
def booking_pdf(request, booking_id):
    """Generate a styled TravelMate Electronic Booking Summary PDF."""

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        SimpleDocTemplate,
        Paragraph,
        Spacer,
        Table,
        TableStyle,
        KeepTogether,
    )
    from reportlab.graphics.barcode import qr
    from reportlab.graphics.shapes import Drawing

    booking = get_object_or_404(
        Booking.objects.prefetch_related("passengers"),
        id=booking_id,
        user=request.user
    )

    buffer = BytesIO()

    blue = colors.HexColor("#123B75")
    light_blue = colors.HexColor("#EAF2FC")
    dark = colors.HexColor("#172B4D")
    grey = colors.HexColor("#64748B")
    border = colors.HexColor("#CBD5E1")
    white = colors.white

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "TicketTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=19,
        leading=23,
        textColor=blue,
        alignment=TA_LEFT,
        spaceAfter=3,
    )

    subtitle_style = ParagraphStyle(
        "TicketSubtitle",
        parent=styles["Normal"],
        fontSize=8,
        textColor=grey,
        leading=11,
    )

    section_style = ParagraphStyle(
        "TicketSection",
        parent=styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=white,
    )

    label_style = ParagraphStyle(
        "TicketLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7,
        leading=9,
        textColor=grey,
    )

    value_style = ParagraphStyle(
        "TicketValue",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=dark,
    )

    small_style = ParagraphStyle(
        "TicketSmall",
        parent=styles["Normal"],
        fontSize=7,
        leading=9,
        textColor=dark,
    )

    center_style = ParagraphStyle(
        "TicketCenter",
        parent=value_style,
        alignment=TA_CENTER,
    )

    def P(value, style=value_style):
        return Paragraph(escape(str(value or "Not available")), style)

    def section(title):
        table = Table(
            [[Paragraph(escape(title.upper()), section_style)]],
            colWidths=[170 * mm],
        )
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), blue),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("ROUNDEDCORNERS", [4, 4, 4, 4]),
        ]))
        return table

    def detail_cell(label, value):
        return [
            Paragraph(escape(label.upper()), label_style),
            P(value),
        ]

    def detail_table(items, widths=None):
        data = []
        for row_items in items:
            row = []
            for label, value in row_items:
                row.append(detail_cell(label, value))
            data.append(row)

        if widths is None:
            widths = [85 * mm, 85 * mm]

        table = Table(data, colWidths=widths)

        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), light_blue),
            ("BOX", (0, 0), (-1, -1), 0.5, border),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, border),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]))

        return table

    def draw_page(canvas_obj, doc):
        canvas_obj.saveState()

        page_width, page_height = A4

        # Header
        canvas_obj.setFillColor(blue)
        canvas_obj.rect(
            0,
            page_height - 25 * mm,
            page_width,
            25 * mm,
            fill=1,
            stroke=0
        )

        canvas_obj.setFillColor(white)
        canvas_obj.setFont("Helvetica-Bold", 18)
        canvas_obj.drawString(
            18 * mm,
            page_height - 13 * mm,
            "TRAVELMATE"
        )

        canvas_obj.setFont("Helvetica", 8)
        canvas_obj.drawString(
            18 * mm,
            page_height - 19 * mm,
            "ELECTRONIC BOOKING SUMMARY"
        )

        canvas_obj.setFont("Helvetica-Bold", 8)
        canvas_obj.drawRightString(
            page_width - 18 * mm,
            page_height - 14 * mm,
            "TRAVEL DOCUMENT"
        )

        canvas_obj.setFont("Helvetica", 7)
        canvas_obj.drawRightString(
            page_width - 18 * mm,
            page_height - 19 * mm,
            "Not an IRCTC ticket"
        )

        # Footer
        canvas_obj.setStrokeColor(border)
        canvas_obj.line(
            18 * mm, 15 * mm,
            page_width - 18 * mm, 15 * mm
        )

        canvas_obj.setFillColor(grey)
        canvas_obj.setFont("Helvetica", 7)
        canvas_obj.drawCentredString(
            page_width / 2,
            10 * mm,
            "TravelMate AI | Your journey, simplified."
        )

        canvas_obj.restoreState()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=32 * mm,
        bottomMargin=21 * mm,
        title="TravelMate Booking Document",
        author="TravelMate AI",
    )

    story = []

    # Booking reference and status
    reference_data = [[
        [
            Paragraph("BOOKING REFERENCE", label_style),
            Paragraph(
                escape(str(booking.booking_reference)),
                ParagraphStyle(
                    "ReferenceValue",
                    parent=value_style,
                    fontSize=10,
                )
            ),
        ],
        [
            Paragraph("BOOKING STATUS", label_style),
            P(booking.get_booking_status_display()),
        ],
    ]]

    reference_table = Table(
        reference_data,
        colWidths=[110 * mm, 60 * mm],
    )
    reference_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), light_blue),
        ("BOX", (0, 0), (-1, -1), 0.8, blue),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))

    story.extend([
        reference_table,
        Spacer(1, 5 * mm),
        section("Journey Details"),
        Spacer(1, 2 * mm),
    ])

    story.append(detail_table([
        [
            ("Booked From", f"{booking.source_name} ({booking.source_code})"),
            ("Destination", f"{booking.destination_name} ({booking.destination_code})"),
        ],
        [
            ("Boarding Station", f"{booking.source_name} ({booking.source_code})"),
            ("Journey Date", booking.journey_date.strftime("%d-%m-%Y")),
        ],
        [
            ("Booking Date", booking.created_at.strftime("%d-%m-%Y")),
            ("Total Passengers", booking.total_passengers),
        ],
    ]))

    story.extend([
        Spacer(1, 4 * mm),
        section("Train Details"),
        Spacer(1, 2 * mm),
    ])

    story.append(detail_table([
        [
            ("Train Number", booking.train_number),
            ("Train Name", booking.train_name),
        ],
        [
            ("Travel Class", booking.get_travel_class_display()),
            ("Quota", booking.get_quota_display()),
        ],
    ]))

    story.extend([
        Spacer(1, 4 * mm),
        section("Passenger Details"),
        Spacer(1, 2 * mm),
    ])

    passenger_data = [[
        P("#", label_style),
        P("PASSENGER NAME", label_style),
        P("AGE", label_style),
        P("GENDER", label_style),
        P("BERTH PREFERENCE", label_style),
    ]]

    for index, passenger in enumerate(booking.passengers.all(), start=1):
        passenger_data.append([
            P(index, small_style),
            P(passenger.full_name, small_style),
            P(passenger.age, small_style),
            P(passenger.get_gender_display(), small_style),
            P(
                passenger.get_berth_preference_display() or "No preference",
                small_style
            ),
        ])

    passenger_table = Table(
        passenger_data,
        colWidths=[10 * mm, 57 * mm, 15 * mm, 25 * mm, 63 * mm],
        repeatRows=1,
    )

    passenger_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), light_blue),
        ("TEXTCOLOR", (0, 0), (-1, 0), blue),
        ("GRID", (0, 0), (-1, -1), 0.5, border),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))

    story.append(passenger_table)

    story.extend([
        Spacer(1, 4 * mm),
        section("Payment Details"),
        Spacer(1, 2 * mm),
    ])

    fare = (
        f"Rs. {booking.total_fare:,.0f} (approx.)"
        if booking.total_fare
        else "Check on IRCTC"
    )

    story.append(detail_table([
        [
            ("Total Fare", fare),
            ("Payment Status", "Not processed by TravelMate"),
        ],
    ]))

    story.append(Spacer(1, 5 * mm))

    # QR code contains only the TravelMate reference.
    qr_widget = qr.QrCodeWidget(
        f"TravelMate Booking Reference: {booking.booking_reference}"
    )
    bounds = qr_widget.getBounds()
    qr_width = bounds[2] - bounds[0]
    qr_height = bounds[3] - bounds[1]

    qr_drawing = Drawing(
        25 * mm,
        25 * mm,
        transform=[
            (25 * mm) / qr_width,
            0,
            0,
            (25 * mm) / qr_height,
            0,
            0,
        ]
    )
    qr_drawing.add(qr_widget)

    qr_text = [
        Paragraph("TRAVELMATE REFERENCE QR", label_style),
        Paragraph(
            "Scan to read the TravelMate booking reference. "
            "This QR is not a railway PNR.",
            small_style
        ),
    ]

    qr_table = Table(
        [[qr_text, qr_drawing]],
        colWidths=[135 * mm, 35 * mm],
    )
    qr_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), light_blue),
        ("BOX", (0, 0), (-1, -1), 0.5, border),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))

    story.append(qr_table)
    story.append(Spacer(1, 4 * mm))

    notice = Table([[
        Paragraph(
            "<b>IMPORTANT INFORMATION</b><br/>"
            "This document confirms that your details have been saved "
            "in TravelMate AI. It is not a confirmed railway reservation. "
            "No IRCTC PNR, railway payment or ticket has been generated.",
            small_style
        )
    ]], colWidths=[170 * mm])

    notice.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF7ED")),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#FDBA74")),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))

    story.append(KeepTogether([notice]))

    doc.build(
        story,
        onFirstPage=draw_page,
        onLaterPages=draw_page
    )

    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/pdf"
    )
    response["Content-Disposition"] = (
        f'attachment; filename="TravelMate_Ticket_{booking.id}.pdf"'
    )

    buffer.close()
    return response


@login_required
@require_POST
def booking_cancel(request, booking_id):
    booking = get_object_or_404(
        Booking,
        id=booking_id,
        user=request.user
    )

    if booking.booking_status in (
        Booking.BookingStatus.DRAFT,
        Booking.BookingStatus.SUBMITTED,
    ):
        booking.booking_status = Booking.BookingStatus.CANCELLED
        booking.save(
            update_fields=["booking_status", "updated_at"]
        )
        messages.success(
            request,
            "TravelMate booking record cancelled."
        )
    else:
        messages.error(
            request,
            "This booking cannot be cancelled from TravelMate."
        )

    return redirect(
        "bookings:detail",
        booking_id=booking.id
    )