# Teztecchutkarsh form inventory

## Sources

On 2026-12-26, the public HTML of the [homepage](https://teztecchutkarsh.com/)
and [Contact Us](https://teztecchutkarsh.com/contact-us/) was inspected.
The supplied screenshots identify the matching forms. No submissions were sent.
The field names below come from HTML form controls. Required status comes from
the Contact Form 7 required-validation class and aria-required attribute.
Server-side rules may differ and should be checked before production use.

## Student application

Configuration `examples/teztecchutkarsh/config.yaml`. Contact Form 7 ID 770.

| Label | HTML name | Required in markup |
| --- | --- | --- |
| Full Name | student-name | Yes |
| Email Address | student-email | Yes |
| Mobile Number | student-phone | Yes |
| Highest Qualification | student-qualification | No |
| Course Interested In | student-course | Yes |
| Why do you want to join? | student-message | No |

Course values are App Development, Website/Software Development, Python
Programming, Artificial Intelligence, Machine Learning, UI/UX Design,
Graphic Designing, .NET Development, Digital Marketing, Video Editing,
Java Development and Full Stack Development.

## Trainer application

Configuration `examples/teztecchutkarsh/trainer.config.yaml`. Contact Form 7 ID 771.

| Label | HTML name | Required in markup |
| --- | --- | --- |
| Full Name | trainer-name | Yes |
| Email Address | trainer-email | Yes |
| Mobile Number | trainer-phone | Yes |
| Area of Expertise | trainer-expertise | No |
| Years of Experience | trainer-experience | Yes |
| Brief Introduction | trainer-introcution | No |

Experience values are 01 through 10 and 10+. The spelling of
`trainer-introcution` is preserved from the website. The canonical field is
`brief_intro`.

## Admissions enquiry

Configuration `examples/teztecchutkarsh/admissions.config.yaml`.
Contact Form 7 ID 772.

| Label | HTML name | Required in markup |
| --- | --- | --- |
| Name | text-534 | No |
| Email | email-135 | Yes |
| Mobile No. | tel-344 | No |
| Subject | text-709 | No |
| Message | textarea-868 | No |

## Sample submissions

The corresponding `sample-submissions.json`, `trainer.samples.json` and
`admissions.samples.json` contain synthetic examples using the verified
control names. They represent field values only. Contact Form 7 also sends
internal metadata and may use multipart form encoding.

No actual submitted payloads were available for inspection. Obtain an
authorized, redacted submission per form to confirm transport, metadata,
server-side validation and any integration-specific transformations before
production deployment. Preserve the form ID to select the right mapping.
