`timescale 1ns/1ps
module test;
 reg clk=0,rst=1,start=0;always #5 clk=~clk;
 reg [7:0] op;reg [255:0] payload;reg [6:0] idx;wire done;wire [47:0] word;
 learn dut(clk,rst,start,op,payload,32'd0,1'b0,idx,done,word);
 integer fd,out,i,pages=0;
 task forbidden;
  input [7:0] code;
  begin op=code;payload=0;idx=0;start=1;@(negedge clk);start=0;while(!done)@(negedge clk);
   if(word!==48'hbad0bad0bad0)$fatal(1,"illegal phase accepted: %h",op);end
 endtask
 initial begin
  fd=$fopen("commands.in","r");out=$fopen("sim.hex","w");if(!fd||!out)$fatal(1,"file");
  repeat(5)@(negedge clk);rst=0;
  forbidden(8'h94);forbidden(8'h92);
  while($fscanf(fd,"%h %h\n",op,payload)==2)begin
   for(i=0;i<128;i=i+1)begin
    idx=i;start=1;@(negedge clk);start=0;while(!done)@(negedge clk);
    if(^word===1'bx||(i==0&&word[47:32]!=16'h4b31))$fatal(1,"bad page %0d word %0d: %h",pages,i,word);
    $fdisplay(out,"%012h",word);
   end
   if(op==8'h92)forbidden(8'h94);
   else if(op==8'h93)begin
    if(!dut.a_empty||!dut.env_empty||!dut.isolated||!dut.cut_ok||dut.questions!=0||dut.route!=0)$fatal(1,"wipe");
    forbidden(8'h92);
   end else if(op==8'h94)begin forbidden(8'h94);forbidden(8'h92);end
   pages=pages+1;
  end
  $fclose(out);$display("K01 PASS pages=%0d",pages);$finish;
 end
 initial #75000000 $fatal(1,"timeout");
endmodule
